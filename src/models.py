from django.db import models
from django.contrib.auth.models import User
from django.db.models import Sum, Q, F, Window
from django.conf import settings
import uuid
from decimal import Decimal

from django.db.models.functions import Rank
import re


# Gender follows the class: every class is named "... BOYS ..." or "... GIRLS ...",
# and report-card comments are gender-specific (Arabic فاز/فازت, له/لها).
_BOYS_CLASS = re.compile(r'\bBOYS?\b', re.IGNORECASE)
_GIRLS_CLASS = re.compile(r'\bGIRLS?\b', re.IGNORECASE)


def gender_for_class(school_class):
    """'Male' for a boys' class, 'Female' for a girls' class, else None."""
    name = getattr(school_class, 'name', '') or ''
    if _BOYS_CLASS.search(name):
        return 'Male'
    if _GIRLS_CLASS.search(name):
        return 'Female'
    return None


def normalize_gender(value):
    """Map MALE / male / M / boy -> 'Male' and FEMALE / F / girl -> 'Female'."""
    cleaned = (value or '').strip().lower()
    if cleaned in ('m', 'male', 'boy'):
        return 'Male'
    if cleaned in ('f', 'female', 'girl'):
        return 'Female'
    return (value or '').strip() or None


def sync_class_genders(students):
    """Re-apply the class gender rule after a bulk .update() (promote/transfer),
    which skips Student.save()."""
    for school_class in SchoolClass.objects.filter(student__in=students).distinct():
        gender = gender_for_class(school_class)
        if gender:
            students.filter(enrolled_class=school_class).exclude(gender=gender).update(gender=gender)


# Utility function for ordinal representation
def ordinal(n):
    """Convert an integer into its ordinal representation."""
    if 10 <= n % 100 <= 20:
        suffix = 'th'
    else:
        suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return str(n) + suffix

# Guardian Model
class Guardian(models.Model):
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    phone_number = models.CharField(max_length=15)
    email = models.EmailField(blank=True, null=True)
    relationship = models.CharField(max_length=50)  # e.g., Mother, Father, etc.
    address = models.TextField(blank=True, null=True)
    occupation = models.CharField(max_length=100, blank=True, null=True)
    qualification = models.CharField(max_length=100, blank=True, null=True)

    def __str__(self):
        return f"{self.first_name} {self.last_name}"

class Section(models.Model):
    name = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name


# SchoolClass Model
class SchoolClass(models.Model):
    name = models.CharField(max_length=50)
    description = models.TextField(blank=True, null=True)
    level = models.CharField(max_length=20)  # e.g., "Grade 1", "JSS 2", "SS 3"
    arm = models.CharField(max_length=1, choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')], default='A')
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="classes", null=True, blank=True)

    def __str__(self):
        return f"{self.name} {self.arm}"

# Student

class Student(models.Model):
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('graduated', 'Graduated'),
        ('suspended', 'Suspended'),
    ]


    ADMISSION_STATUS_CHOICES = [
        ('admitted', 'Admitted'),
        ('not_admitted', 'Not Admitted'),
    ]


    admission_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    date_of_birth = models.DateField(null=True, blank=True)
    place_of_birth = models.CharField(max_length=100, blank=True, null=True)
    gender = models.CharField(max_length=200, null=True, blank=True)
    native_language = models.CharField(max_length=50, blank=True, null=True)
    blood_group = models.CharField(max_length=10, blank=True, null=True)
    genotype = models.CharField(max_length=10, blank=True, null=True)
    has_ailment = models.BooleanField(default=False)
    ailment_details = models.TextField(blank=True, null=True)
    address = models.TextField(null=True, blank=True)
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    guardians = models.ManyToManyField('Guardian', blank=True)
    enrolled_class = models.ForeignKey('SchoolClass', on_delete=models.SET_NULL, null=True, blank=True)
    enrollment_date = models.DateField(auto_now_add=True)
    photo = models.ImageField(upload_to='students/photos/', blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    admission_status = models.CharField(max_length=20, choices=ADMISSION_STATUS_CHOICES, default='admitted')
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    admitted_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.first_name} {self.last_name}"

    def save(self, *args, **kwargs):
        # A boys' class means Male and a girls' class means Female, whatever the
        # form or Excel upload said; otherwise just tidy MALE/F/etc.
        self.gender = gender_for_class(self.enrolled_class) or normalize_gender(self.gender)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'gender' not in update_fields:
            kwargs['update_fields'] = list(update_fields) + ['gender']
        super().save(*args, **kwargs)



# Subject Model
class Subject(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name

# Session Model
class Session(models.Model):
    name = models.CharField(max_length=20)  # e.g., "2023/2024"
    start_date = models.DateField()
    end_date = models.DateField()
    current = models.BooleanField(default=False)  # To indicate the active session

    # Maximum mid-term assessment score per subject for this session (e.g.
    # 20, or 10 from 2026/2027 onward). Defaults to 20 so every past session
    # keeps meaning exactly what it always meant - changing this on an old
    # session would silently reinterpret already-graded scores. See
    # src/midterm_grading.py for the achievement key each value maps to.
    midterm_max_score = models.PositiveSmallIntegerField(default=20)

    def __str__(self):
        return self.name
    
    def save(self, *args, **kwargs):
        if self.current:
            # Ensure only one session is marked as current
            Session.objects.filter(current=True).update(current=False)
        super(Session, self).save(*args, **kwargs)

# Term Model
class Term(models.Model):
    name = models.CharField(max_length=50)  # e.g., "First Term", "Second Term"
    session = models.ForeignKey(Session, on_delete=models.CASCADE)
    start_date = models.DateField()
    end_date = models.DateField()
    next_term_resupmtion = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = ('name', 'session')  # To prevent duplicate terms in the same session

    def __str__(self):
        return f"{self.name} - {self.session.name}"



class Result(models.Model):
    student = models.ForeignKey('Student', on_delete=models.CASCADE)
    subject = models.ForeignKey('Subject', on_delete=models.CASCADE)
    class_assigned = models.ForeignKey('SchoolClass', on_delete=models.CASCADE)
    session = models.ForeignKey('Session', on_delete=models.CASCADE)
    term = models.ForeignKey('Term', on_delete=models.CASCADE)
    ca1_marks = models.IntegerField(verbose_name="1st CA Marks")
    ca2_marks = models.IntegerField(verbose_name="2nd CA Marks")
    home_work_marks = models.IntegerField(verbose_name="Home Work Marks")
    activity_marks = models.IntegerField(verbose_name="Activity Marks")
    exam_marks = models.IntegerField(verbose_name="Exam Marks")

    class Meta:
        unique_together = ('student', 'subject', 'session', 'term', 'class_assigned') 
    
    # ✅ ADDED: class-level cache
    _position_cache = {}

    @property
    def total_marks(self):
        return (
            self.ca1_marks
            + self.ca2_marks
            + self.home_work_marks
            + self.activity_marks
            + self.exam_marks
        )

    @property
    def grade(self):
        if 76 <= self.total_marks <= 100:
            return 'A+'
        elif 70 <= self.total_marks <= 75:
            return 'A'
        elif 65 <= self.total_marks <= 69:
            return 'A-'
        elif 60 <= self.total_marks <= 64:
            return 'B+'
        elif 55 <= self.total_marks <= 59:
            return 'B'
        elif 50 <= self.total_marks <= 54:
            return 'B-'
        elif 46 <= self.total_marks <= 49:
            return 'C+'
        elif 43 <= self.total_marks <= 45:
            return 'C'
        elif 39 <= self.total_marks <= 42:
            return 'C-'
        elif 0 <= self.total_marks <= 38:
            return 'F'
        else:
            return 'Invalid Marks'

    def calculate_position(self):
        """
        Calculate the rank of the current result (`self`) among all results for the same subject,
        session, term, and class_assigned, handling ties.
        """

        # ✅ UNIQUE KEY FOR CACHE
        key = (
            self.subject_id,
            self.session_id,
            self.term_id,
            self.class_assigned_id
        )

        # ✅ RETURN FROM CACHE IF AVAILABLE
        if key in Result._position_cache:
            return Result._position_cache[key].get(self.id)

        # Fetch all results for the same subject, session, term, and class_assigned
        results = Result.objects.filter(
            subject=self.subject,
            session=self.session,
            term=self.term,
            class_assigned=self.class_assigned
        )

        # Remove duplicates manually
        unique_results = {}
        for r in results:
            unique_results[r.student_id] = r  # overwrite duplicates

        results = list(unique_results.values())
        print("TOTAL RECORDS:", len(results))
        # Compute total marks dynamically for each result
        unique_results = {}
        for r in results:
            unique_results[r.student_id] = r

        results = list(unique_results.values())

        total_scores = [(result.id, result.total_marks) for result in results]
        # Sort total scores in descending order
        total_scores.sort(key=lambda x: x[1], reverse=True)

        # Assign ranks, handling ties
        rank = 1
        positions = {}

        for idx, (result_id, marks) in enumerate(total_scores):
            if idx > 0 and marks < total_scores[idx - 1][1]:
                rank = idx + 1
            positions[result_id] = rank

        # ✅ STORE IN CACHE
        Result._position_cache[key] = positions

        # Return the position of `self`
        print("DEBUG →", self.student, self.subject, self.class_assigned, self.term, self.session)
        return positions.get(self.id)

    @property
    def subject_position(self):
        return ordinal(self.calculate_position())

    # ✅ OPTIONAL BUT IMPORTANT: clear cache when data changes
    def save(self, *args, **kwargs):
        Result._position_cache = {}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student} - {self.subject} ({self.term.name} {self.session.name} - {self.class_assigned.name})"

class StudentBehaviouralAssessment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    session = models.ForeignKey(Session, on_delete=models.CASCADE)
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE)
    conduct = models.IntegerField(default=0)
    punctuality = models.IntegerField(default=0)
    dedication = models.IntegerField(default=0)
    participation = models.IntegerField(default=0)
    hospitality = models.IntegerField(default=0)
    neatness = models.IntegerField(default=0)
    creativity = models.IntegerField(default=0)
    physical = models.IntegerField(default=0)


    def __str__(self):
        return f'{self.session} {self.term} {self.school_class} {self.student}'

# Department Model
class Department(models.Model):
    name = models.CharField(max_length=100)

# Role Model
class Role(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name

# Staff Model
class Staff(models.Model):
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=15)
    address = models.TextField()
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True)
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True)
    date_joined = models.DateField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=[('active', 'Active'), ('inactive', 'Inactive')])

    def __str__(self):
        return f"{self.first_name} {self.last_name}"

# LeaveRecord Model
class LeaveRecord(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=[('approved', 'Approved'), ('pending', 'Pending'), ('rejected', 'Rejected')])
    leave_type = models.CharField(max_length=50, choices=[('sick', 'Sick'), ('casual', 'Casual'), ('annual', 'Annual'), ('maternity', 'Maternity')])

    def __str__(self):
        return f"Leave Record for {self.staff}"

# StudentAttendanceRecord Model
class StudentAttendanceRecord(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    date = models.DateField()
    status = models.CharField(max_length=10, choices=[('present', 'Present'), ('absent', 'Absent'), ('late', 'Late')])
    session = models.ForeignKey(Session, on_delete=models.CASCADE)
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    remark = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"Attendance Record for {self.student} for {self.term} {self.session} Academic Session"

# StaffAttendanceRecord Model
class StaffAttendanceRecord(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE)
    date = models.DateField()
    status = models.CharField(max_length=10, choices=[('present', 'Present'), ('absent', 'Absent'), ('late', 'Late')])
    session = models.ForeignKey(Session, on_delete=models.CASCADE)
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    remark = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"Attendance Record for {self.staff} for {self.term} {self.session} Academic Session"

class FeeStructure(models.Model):
    STUDENT_TYPE_CHOICES = [
        ("new", "New Intake"),
        ("returning", "Returning"),
    ]

    TERM_GROUP_CHOICES = [
        ("first", "First Term"),
        ("second", "Second Term"),
        ("third", "Third Term"),
    ]

    section = models.ForeignKey(
        Section,
        on_delete=models.CASCADE,
        null=True, blank=True
    )

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE
    )

    term_group = models.CharField(
        max_length=20,
        choices=TERM_GROUP_CHOICES
    )

    student_type = models.CharField(
        max_length=20,
        choices=STUDENT_TYPE_CHOICES
    )

    transport = models.BooleanField(
        default=False,
        help_text="Includes transportation fee"
    )

    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (
            "section",
            "session",
            "term_group",
            "student_type",
            "transport",
        )

    def __str__(self):
        return (
            f"{self.section} | "
            f"{self.get_term_group_display()} | "
            f"{self.get_student_type_display()} | "
            f"{'With Transport' if self.transport else 'No Transport'}"
        )



# Canonical item-type categories used to filter/report on payments regardless
# of whether the money came in as part of a bundled school-fees payment (via
# FeeComponent) or as a standalone Other Fee (via OtherFeeStructure) - see
# PaymentLineItem. Kept as a plain choices list (not a separate model) since
# the set is small, fixed, and shared by two otherwise-unrelated models.
FEE_ITEM_CATEGORY_CHOICES = [
    ("tuition", "Tuition"),
    ("learning_materials", "Learning Materials"),
    ("feeding", "Feeding"),
    ("uniform", "Uniform"),
    ("ta_fees", "TA Fees"),
    ("transportation", "Transportation"),
    ("tahfeez", "Tahfeez"),
    ("other", "Other"),
]


class FeeComponent(models.Model):
    fee_structure = models.ForeignKey(
        FeeStructure,
        related_name="components",
        on_delete=models.CASCADE
    )

    name = models.CharField(
        max_length=50,
        help_text="e.g. Tuition, Feeding, Transport, Uniform"
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    category = models.CharField(
        max_length=20,
        choices=FEE_ITEM_CATEGORY_CHOICES,
        default="other",
        help_text="Item type used to filter/report payments, independent of the free-text name.",
    )

    def __str__(self):
        return f"{self.name} – {self.amount}"


# Category Model for Item Categorization
class Category(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name

# Supplier Model to Manage Supplier Information
class Supplier(models.Model):
    name = models.CharField(max_length=100)
    contact_email = models.EmailField(blank=True, null=True)
    contact_phone = models.CharField(max_length=15, blank=True, null=True)
    address = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name

# Item Model to Manage Inventory Items
class Item(models.Model):
    name = models.CharField(max_length=100)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.TextField(blank=True, null=True)
    quantity_in_stock = models.IntegerField()
    reorder_level = models.IntegerField()
    expiry_date = models.DateField(null=True, blank=True)  # Optional field for perishable items

    def __str__(self):
        return self.name

# Inventory Transaction Model to Track Stock Movements
class InventoryTransaction(models.Model):
    TRANSACTION_TYPES = [
        ('addition', 'Addition'),
        ('removal', 'Removal'),
        ('adjustment', 'Adjustment'),
    ]
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    transaction_type = models.CharField(max_length=50, choices=TRANSACTION_TYPES)
    quantity = models.IntegerField()
    date = models.DateField(auto_now_add=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.transaction_type} of {self.quantity} {self.item.name} on {self.date}"

# Purchase Order Model to Manage Orders from Suppliers
class PurchaseOrder(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    quantity_ordered = models.IntegerField()
    received_quantity = models.IntegerField(default=0)  # Track received quantity for partial deliveries
    price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    order_date = models.DateField(auto_now_add=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)

    @property
    def total_cost(self):
        return self.quantity_ordered * self.price_per_unit

    def save(self, *args, **kwargs):
        # Automatically update stock quantity if the order is marked as received
        if self.received_date:
            difference = self.received_quantity - self.item.quantity_in_stock
            self.item.quantity_in_stock += difference
            self.item.save()
        super(PurchaseOrder, self).save(*args, **kwargs)

    def __str__(self):
        return f"Order for {self.item.name} on {self.order_date}"



class HowYouFindUs(models.Model):
    student = models.OneToOneField('Student', on_delete=models.CASCADE)
    source = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.student.first_name} - {self.source}"

class SchoolConfig(models.Model):
    header_image = models.ImageField(upload_to='school_images/')
    signature_image = models.ImageField(upload_to='school_images/')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"School Configuration - Last updated at {self.updated_at}"


class Token(models.Model):
    token_code = models.CharField(max_length=20, unique=True)  # Unique token identifier
    usage_count = models.PositiveIntegerField(default=0)  # Tracks usage count
    max_usage = models.PositiveIntegerField(default=5)  # Max allowable usage
    associated_student = models.ForeignKey(Student, null=True, blank=True, on_delete=models.SET_NULL)
    session = models.ForeignKey(Session, null=True, blank=True, on_delete=models.SET_NULL)
    term = models.ForeignKey(Term, null=True, blank=True, on_delete=models.SET_NULL)
    is_active = models.BooleanField(default=True)  # If token is valid

    def __str__(self):
        return self.token_code

    def use_token(self, student, session, term):
        """
        Function to handle token usage.
        Associates student, session, and term on first use.
        Increments usage and disables token if limit is reached.
        """
        if not self.is_active:
            raise ValueError("This token is no longer active.")

        if self.usage_count >= self.max_usage:
            self.is_active = False
            self.save()
            raise ValueError("This token has reached its maximum usage.")

        if self.associated_student:
            if self.associated_student != student or self.session != session or self.term != term:
                raise ValueError("This token is already associated with another student/session/term.")

        # Associate token on first use
        if self.usage_count == 0:
            self.associated_student = student
            self.session = session
            self.term = term

        # Increment usage count
        self.usage_count += 1

        # Disable token if max usage reached
        if self.usage_count >= self.max_usage:
            self.is_active = False

        self.save()




# Tahfeez Result Model
class TahfeezResult(models.Model):
    student = models.ForeignKey('Student', on_delete=models.CASCADE)
    subject = models.ForeignKey('Subject', on_delete=models.CASCADE)
    class_assigned = models.ForeignKey('SchoolClass', on_delete=models.CASCADE)
    session = models.ForeignKey('Session', on_delete=models.CASCADE)
    term = models.ForeignKey('Term', on_delete=models.CASCADE)
    marks = models.IntegerField(verbose_name="Marks")

    @property
    def total_marks(self):
        # Calculate the total marks for the student in the specific session, term, and class
        total = TahfeezResult.objects.filter(
            student=self.student,
            session=self.session,
            term=self.term,
            class_assigned=self.class_assigned
        ).aggregate(total=Sum('marks'))['total']
        return total if total else 0

    @property
    def class_position(self):
        # Get total marks for all students in the same class, session, and term
        student_totals = TahfeezResult.objects.filter(
            session=self.session,
            term=self.term,
            class_assigned=self.class_assigned
        ).values('student').annotate(total=Sum('marks')).order_by('-total')

        # Handle ties by assigning the same rank to students with equal total marks
        rank = 1
        ranked_students = {}
        previous_total = None

        for index, student in enumerate(student_totals):
            if previous_total is None or student['total'] < previous_total:
                rank = index + 1  # Update rank only if total marks are lower
            ranked_students[student['student']] = rank
            previous_total = student['total']

        # Return the rank of the current student
        return ordinal(ranked_students.get(self.student.id, None))

    @property
    def grade(self):
        if 76 <= self.total_marks <= 100:
            return 'A+'
        elif 70 <= self.total_marks <= 75:
            return 'A'
        elif 65 <= self.total_marks <= 69:
            return 'A-'
        elif 60 <= self.total_marks <= 64:
            return 'B+'
        elif 55 <= self.total_marks <= 59:
            return 'B'
        elif 50 <= self.total_marks <= 54:
            return 'B-'
        elif 46 <= self.total_marks <= 49:
            return 'C+'
        elif 43 <= self.total_marks <= 45:
            return 'C'
        elif 39 <= self.total_marks <= 42:
            return 'C-'
        elif 0 <= self.total_marks <= 38:
            return 'F'
        else:
            return 'Invalid Marks'

    def __str__(self):
        return f"{self.student} - {self.class_assigned} ({self.term.name} {self.session.name})"

# Mid Term
class MidTermResult(models.Model):
    student = models.ForeignKey('Student', on_delete=models.CASCADE)
    subject = models.ForeignKey('Subject', on_delete=models.CASCADE)
    class_assigned = models.ForeignKey('SchoolClass', on_delete=models.CASCADE)
    session = models.ForeignKey('Session', on_delete=models.CASCADE)
    term = models.ForeignKey('Term', on_delete=models.CASCADE)
    score = models.IntegerField(verbose_name="Score")
    achievement = models.CharField(max_length=50)

    def __str__(self):
        return f"Mid Term Score {self.student} - {self.class_assigned} ({self.term.name} {self.session.name} {self.subject.name})"


# EYFS (Kindergarten & Reception) assessment - a skills checklist rated
# Emerging/Developing/Secure, replacing the CA/Exam Result model for these
# two sections only. Skills are tagged by term_number (1/2/3) rather than a
# specific Term FK so the same curriculum applies across sessions, and new
# terms' skill lists can be added later via the admin without a code change.
class EYFSSkillArea(models.Model):
    LEVEL_CHOICES = [
        ('KINDERGARTEN', 'Kindergarten'),
        ('RECEPTION', 'Reception'),
        ('BOTH', 'Both'),
    ]

    name = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)
    level = models.CharField(max_length=20, choices=LEVEL_CHOICES, default='BOTH')

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class EYFSSkill(models.Model):
    TERM_CHOICES = [(1, 'First Term'), (2, 'Second Term'), (3, 'Third Term')]

    area = models.ForeignKey(EYFSSkillArea, on_delete=models.CASCADE, related_name='skills')
    name = models.CharField(max_length=200)
    term_number = models.PositiveSmallIntegerField(choices=TERM_CHOICES)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['area__order', 'order']
        unique_together = ('area', 'name', 'term_number')

    def __str__(self):
        return f"{self.area.name}: {self.name} (Term {self.term_number})"


class EYFSAssessment(models.Model):
    RATING_CHOICES = [
        ('E', 'Emerging'),
        ('D', 'Developing'),
        ('S', 'Secure'),
    ]

    student = models.ForeignKey('Student', on_delete=models.CASCADE)
    skill = models.ForeignKey('EYFSSkill', on_delete=models.CASCADE)
    class_assigned = models.ForeignKey('SchoolClass', on_delete=models.CASCADE)
    session = models.ForeignKey('Session', on_delete=models.CASCADE)
    term = models.ForeignKey('Term', on_delete=models.CASCADE)
    rating = models.CharField(max_length=1, choices=RATING_CHOICES)

    class Meta:
        unique_together = ('student', 'skill', 'session', 'term')

    def __str__(self):
        return f"{self.student} - {self.skill} ({self.rating})"


class EYFSReportComment(models.Model):
    student = models.ForeignKey('Student', on_delete=models.CASCADE)
    class_assigned = models.ForeignKey('SchoolClass', on_delete=models.CASCADE)
    session = models.ForeignKey('Session', on_delete=models.CASCADE)
    term = models.ForeignKey('Term', on_delete=models.CASCADE)
    teacher_comment = models.TextField(blank=True, default='')
    next_steps_at_home = models.TextField(blank=True, default='')

    class Meta:
        unique_together = ('student', 'session', 'term')

    def __str__(self):
        return f"EYFS comment - {self.student} ({self.term.name} {self.session.name})"



# Payment Model


class PaymentBatch(models.Model):
    reference = models.CharField(max_length=100, unique=True)
    parent_email = models.EmailField()
    parent_phone = models.CharField(max_length=20, blank=True, null=True)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    session = models.ForeignKey(Session, on_delete=models.CASCADE)
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    status = models.CharField(
        max_length=20,
        choices=[('pending', 'Pending'), ('success', 'Success'), ('failed', 'Failed')],
        default='pending'
    )
    paystack_fee = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    payment_channel = models.CharField(
        max_length=20, blank=True, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)


    # NEW FIELDS - Add these
    payment_metadata = models.JSONField(blank=True, null=True, help_text='Stores full payment details for audit/webhook')
    webhook_processed = models.BooleanField(default=False, help_text='Tracks if webhook has been fully processed')
    webhook_attempts = models.IntegerField(default=0, help_text='Number of webhook processing attempts')
    last_webhook_attempt = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"{self.reference} - {self.parent_email}"


# Add to models.py
class PaymentMetadata(models.Model):
    """Store payment metadata for webhook processing"""
    batch = models.OneToOneField(PaymentBatch, on_delete=models.CASCADE, related_name='metadata')
    payment_type = models.CharField(max_length=20)  # school_fees or other_fees
    breakdown = models.JSONField()
    parent_data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Metadata for {self.batch.reference}"


class OtherFeeStructure(models.Model):
    name = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        null=True, blank=True
    )

    term = models.ForeignKey(
        Term,
        on_delete=models.CASCADE,
        null=True, blank=True
    )

    active = models.BooleanField(default=True)
    description = models.TextField(blank=True)

    category = models.CharField(
        max_length=20,
        choices=FEE_ITEM_CATEGORY_CHOICES,
        default="other",
        help_text="Item type used to filter/report payments, independent of the free-text name.",
    )

    multi_child_discount_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text=(
            "When a parent pays this fee for more than one child in the same "
            "payment, every child after the first gets this percentage off. "
            "0 means no discount."
        ),
    )

    staff_discount_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text=(
            "Discount applied to every child (including the first) when the "
            "payer enters a valid active PromoCode. Overrides "
            "multi_child_discount_percent rather than stacking with it. "
            "0 means no staff discount for this fee."
        ),
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - ₦{self.amount}"


class PromoCode(models.Model):
    """
    A shared code payers can enter at checkout to unlock each OtherFeeStructure's
    staff_discount_percent - there's no staff flag on parent wallet accounts, so
    this code stands in for one.
    """
    code = models.CharField(max_length=50, unique=True)
    description = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.code



class Payment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    transaction_reference = models.CharField(max_length=50, null=True, blank=True, unique=True)
    fee_structure = models.ForeignKey(FeeStructure, on_delete=models.CASCADE, null=True, blank=True)
    other_fee = models.ForeignKey(
    OtherFeeStructure,
    on_delete=models.CASCADE,
    null=True, blank=True
                )

    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    payment_date = models.DateField(auto_now_add=True)
    payment_method = models.CharField(max_length=50, choices=[
        ('cash', 'Cash'),
        ('bank_transfer', 'Bank Transfer'),
        ('credit_card', 'Credit Card'),
        ('waiver', 'Fee Waiver'),
        ('wallet', 'Wallet'),
    ])
    status = models.CharField(max_length=20, choices=[('paid', 'Paid'), ('pending', 'Pending'), ('overdue', 'Overdue')])
    session = models.ForeignKey(Session, on_delete=models.CASCADE)
    term = models.ForeignKey(Term, on_delete=models.CASCADE)

    payment_batch = models.ForeignKey(
        PaymentBatch,
        on_delete=models.CASCADE,
        related_name='payments',
        null=True,
        blank=True
    )

    # NEW FIELDS - Add these
    payment_metadata = models.JSONField(blank=True, null=True, help_text='Per-payment metadata for reconciliation')
    external_reference = models.CharField(blank=True, null=True, max_length=100, help_text='External system reference (e.g., ERP ID)')
   
    def update_status(self):
        if self.amount_paid >= self.fee_structure.amount:
            self.status = 'paid'
        elif self.payment_date > self.fee_structure.due_date:
            self.status = 'overdue'
        else:
            self.status = 'pending'
        self.save()

    def __str__(self):
        return f"Payment Record for {self.student} for {self.term} {self.session} Academic Session"


class PaymentLineItem(models.Model):
    """
    Breaks a single Payment down into the item(s) it actually paid for, so
    payments can be filtered/reported by item type (uniform, transportation,
    tuition, ...) even when several items were paid together in one bundled
    school-fees payment.

    category/label are snapshotted at creation time from the source
    FeeComponent/OtherFeeStructure rather than looked up live, so relabeling
    or re-categorizing a fee later doesn't silently rewrite what past
    payments say they were for.

    For a bundled school-fees Payment (fee_structure set), one row is created
    per FeeComponent on that structure, with amount_paid allocated across
    them proportionally to each component's share of the total - see
    wallet.services.payment_line_item_service. is_estimated is True here
    because that allocation is a computed split, not something the payer
    chose line-by-line.

    For an Other Fee Payment (other_fee set), exactly one row is created
    mirroring it exactly, so is_estimated is False - it's a paid-for record,
    not an allocation.
    """

    payment = models.ForeignKey(
        Payment,
        on_delete=models.CASCADE,
        related_name="line_items",
    )

    fee_component = models.ForeignKey(
        FeeComponent,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="payment_line_items",
    )

    other_fee = models.ForeignKey(
        OtherFeeStructure,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="payment_line_items",
    )

    category = models.CharField(max_length=20, choices=FEE_ITEM_CATEGORY_CHOICES)
    label = models.CharField(
        max_length=100,
        help_text="Snapshot of the source component/other-fee name at payment time.",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    is_estimated = models.BooleanField(
        default=False,
        help_text="True when amount is a computed proportional split of a bundled payment, not an exact per-item charge.",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["category"]),
        ]

    def __str__(self):
        return f"{self.label} – {self.amount} (Payment #{self.payment_id})"


class PartPaymentApproval(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("used", "Used"),
        ("expired", "Expired"),
    ]

    parent_email = models.EmailField()

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE
    )

    term = models.ForeignKey(
        Term,
        on_delete=models.CASCADE
    )

    approved_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Maximum amount allowed for part payment"
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="active"
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.parent_email} | "
            f"{self.session} | "
            f"{self.term} | "
            f"{self.approved_amount} | "
            f"{self.status}"
        )


class FeeWaiverApproval(models.Model):
    WAIVER_CHOICES = [
        (25, "25%"),
        (50, "50%"),
        (75, "75%"),
        (100, "100%"),
    ]

    STATUS_CHOICES = [
        ("active", "Active"),
        ("used", "Used"),
        ("expired", "Expired"),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="fee_waivers"
    )

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE
    )

    term = models.ForeignKey(
        Term,
        on_delete=models.CASCADE
    )

    waiver_percentage = models.PositiveIntegerField(
        choices=WAIVER_CHOICES
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default="active"
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("student", "session", "term")

    def __str__(self):
        return (
            f"{self.student} | {self.session} | {self.term} | "
            f"{self.waiver_percentage}% | {self.status}"
        )
