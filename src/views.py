# src/views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib import messages
from .models import *
from datetime import datetime, date
import openpyxl
from website.models import Picture
from openpyxl.styles import Alignment
from django.http import HttpResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch
from django.utils.dateparse import parse_date
from django.contrib.auth.models import User
import os
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from django.utils.timezone import now
import logging
from django.db import transaction
from django.db.models import Sum, Q, F

import pandas as pd
from io import BytesIO
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required

import io
import xlsxwriter


import requests
from decimal import Decimal
from django.conf import settings
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.db.models import Sum
from .models import *


from django.db import transaction

import uuid



def calculate_paystack_fee(amount, method):
    amount = Decimal(amount)

    if method == "card":
        fee = amount * Decimal("0.007")
        return min(fee, Decimal("1500")).quantize(Decimal("0.01"))
    return Decimal("300.00")


def generate_txn_ref(batch_ref, suffix):
    """
    Generates a UNIQUE transaction reference per Payment.
    Example: ABCD1234-W-A1B2
    """
    return f"{batch_ref}-{suffix}-{uuid.uuid4().hex[:4].upper()}"



def ordinal(n):
    """Convert an integer into its ordinal representation."""
    if 10 <= n % 100 <= 20:
        suffix = 'th'
    else:
        suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return str(n) + suffix



def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            if hasattr(user, 'parent_account'):
                messages.error(request, 'Parent accounts cannot access the school system. Please use the parent portal.')
                return render(request, 'src/login.html')
            login(request, user)
            request.session['username'] = username  # Set session data
            return redirect('student_list')
        else:
            messages.error(request, 'Invalid username or password')
    return render(request, 'src/login.html')


@login_required(login_url='login')
def user_logout(request):
    logout(request)
    request.session.flush()  # Clear all session data
    return redirect('login')


# View to list all students with bulk upload, class filter, and status filter
@login_required(login_url='login')
def student_list(request):
    # Get the class filter from the query parameters
    class_id = request.GET.get('class_id', None)

    # Status defaults to "active" - previously this list showed every
    # admitted student regardless of status (active/inactive/graduated/
    # suspended) all mixed together with no way to narrow it down.
    status_filter = request.GET.get('status', 'active')
    if status_filter not in ('active', 'inactive', 'graduated', 'suspended', 'all'):
        status_filter = 'active'

    students = Student.objects.filter(admission_status='admitted')
    if status_filter != 'all':
        students = students.filter(status=status_filter)
    if class_id:
        students = students.filter(enrolled_class_id=class_id)

    # Get all available school classes for dropdowns
    school_classes = SchoolClass.objects.all()

    return render(request, 'src/student_list.html', {
        'students': students,
        'school_classes': school_classes,
        'selected_class_id': class_id,  # Pass the selected class ID to the template
        'status_choices': Student.STATUS_CHOICES,
        'selected_status': status_filter,
    })

# src/views.py
@login_required(login_url='login')
def add_student(request):
    if request.method == 'POST':
        # Get student form data
        first_name = request.POST.get('first_name', '')
        last_name = request.POST.get('last_name', '')
        date_of_birth = request.POST.get('date_of_birth', '')
        gender = request.POST.get('gender', '')
        address = request.POST.get('address', '')
        phone_number = request.POST.get('phone_number', '')
        email = request.POST.get('email', '')
        enrolled_class_id = request.POST.get('enrolled_class')
        status = request.POST.get('status', 'inactive')
        admission_number = request.POST.get('admission_number', '')

        # Get guardian form data
        guardian_first_name = request.POST.get('guardian_first_name', '')
        guardian_last_name = request.POST.get('guardian_last_name', '')
        guardian_phone_number = request.POST.get('guardian_phone_number', '')
        guardian_email = request.POST.get('guardian_email', '')
        guardian_relationship = request.POST.get('guardian_relationship', '')

        # Get the enrolled class if provided
        enrolled_class = get_object_or_404(SchoolClass, id=enrolled_class_id) if enrolled_class_id else None

        # Create the guardian object
        guardian = Guardian(
            first_name=guardian_first_name,
            last_name=guardian_last_name,
            phone_number=guardian_phone_number,
            email=guardian_email,
            relationship=guardian_relationship
        )
        guardian.save()

        # Create and save the new student
        student = Student(
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            address=address,
            phone_number=phone_number,
            email=email,
            enrolled_class=enrolled_class,
            status=status,
        )
        student.save()

        # Link the student with the guardian
        student.guardians.add(guardian)
        student.save()

        # Generate admission number if not provided
        if not admission_number:
            admission_number = f"GIIA-{datetime.now().year}-{student.id}"
            student.admission_number = admission_number
            student.save()

        messages.success(request, 'Student and guardian added successfully!')
        return redirect('student_list')

    # If GET request, render the add student form
    school_classes = SchoolClass.objects.all()
    return render(request, 'src/add_student.html', {'school_classes': school_classes})




@login_required(login_url='login')
def update_student(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    guardians = student.guardians.all()

    if request.method == 'POST':
        # Get student form data
        student.first_name = request.POST.get('first_name', '')
        student.last_name = request.POST.get('last_name', '')
        student.date_of_birth = request.POST.get('date_of_birth', '')
        student.gender = request.POST.get('gender', '')
        student.address = request.POST.get('address', '')
        student.phone_number = request.POST.get('phone_number', '')
        student.email = request.POST.get('email', '')
        enrolled_class_id = request.POST.get('enrolled_class')
        student.status = request.POST.get('status', 'inactive')
        student.admission_number = request.POST.get('admission_number', student.admission_number)

        # Get or create the enrolled class
        student.enrolled_class = get_object_or_404(SchoolClass, id=enrolled_class_id) if enrolled_class_id else None

        # Update or create guardian details
        guardian_first_name = request.POST.get('guardian_first_name', '')
        guardian_last_name = request.POST.get('guardian_last_name', '')
        guardian_phone_number = request.POST.get('guardian_phone_number', '')
        guardian_email = request.POST.get('guardian_email', '')
        guardian_relationship = request.POST.get('guardian_relationship', '')

        # Assuming only one guardian per student; extend logic if there are multiple
        if guardians.exists():
            guardian = guardians.first()  # Assume updating the first guardian
            guardian.first_name = guardian_first_name
            guardian.last_name = guardian_last_name
            guardian.phone_number = guardian_phone_number
            guardian.email = guardian_email
            guardian.relationship = guardian_relationship
            guardian.save()
        else:
            # Create new guardian if none exist
            guardian = Guardian(
                first_name=guardian_first_name,
                last_name=guardian_last_name,
                phone_number=guardian_phone_number,
                email=guardian_email,
                relationship=guardian_relationship
            )
            guardian.save()
            student.guardians.add(guardian)

        # Save updated student data
        student.save()

        messages.success(request, 'Student and guardian details updated successfully!')
        return redirect('student_list')

    # If GET request, render the update student form
    school_classes = SchoolClass.objects.all()
    context = {
        'student': student,
        'guardians': guardians,
        'school_classes': school_classes,
    }
    return render(request, 'src/update_student.html', context)



# View to delete a student
@login_required(login_url='login')
def delete_student(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    student.delete()
    messages.success(request, 'Student deleted successfully!')
    return redirect('student_list')


@login_required(login_url='login')
def promote_students(request):
    classes = SchoolClass.objects.all()

    if request.method == "POST":
        from_class_id = request.POST.get("from_class")
        to_class_id = request.POST.get("to_class")

        if from_class_id and to_class_id and from_class_id != to_class_id:
            from_class = SchoolClass.objects.get(id=from_class_id)
            to_class = SchoolClass.objects.get(id=to_class_id)

            updated_count = Student.objects.filter(enrolled_class=from_class).update(enrolled_class=to_class)

            messages.success(request, f"{updated_count} students moved from {from_class} to {to_class}.")
            return redirect("promote_students")
        else:
            messages.error(request, "Invalid selection. Please choose different source and destination classes.")

    return render(request, "src/promote_students.html", {"classes": classes})


@login_required(login_url='login')
def transfer_students(request):
    classes = SchoolClass.objects.all()
    students = None
    source_class = None

    if request.method == 'POST':
        student_ids = request.POST.getlist('selected_students')
        target_class_id = request.POST.get('target_class')
        source_class_id = request.POST.get('source_class_id')

        if not student_ids:
            messages.error(request, "No students selected.")
        elif not target_class_id:
            messages.error(request, "Please select a target class.")
        else:
            target_class = get_object_or_404(SchoolClass, pk=target_class_id)
            updated = Student.objects.filter(id__in=student_ids).update(enrolled_class=target_class)
            messages.success(request, f"{updated} student(s) transferred to {target_class}.")
            return redirect(f"{request.path}?class_id={source_class_id}")

        source_class_id = request.POST.get('source_class_id')
        if source_class_id:
            return redirect(f"{request.path}?class_id={source_class_id}")

    class_id = request.GET.get('class_id')
    if class_id:
        source_class = get_object_or_404(SchoolClass, pk=class_id)
        students = Student.objects.filter(enrolled_class=source_class).order_by('last_name', 'first_name')

    return render(request, 'src/transfer_students.html', {
        'classes': classes,
        'students': students,
        'source_class': source_class,
    })


# src/views.py



# Existing views (student_list, add_student, update_student, delete_student, bulk_upload_students)
# src/views.py

# src/views.py
@login_required(login_url='login')
def download_excel_template(request):
    # Create an Excel workbook and sheet
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Student Upload Template"

    # Define headers
    headers = [
        "First Name", "Last Name", "Gender",
    ]
    ws.append(headers)

    # Set column widths to accommodate the headers
    column_widths = {
        'A': 15,  # First Name
        'B': 15,  # Last Name
        'C': 20,  # Gender
        # 'D': 30,  # Address
        # 'E': 15,  # Phone Number
        # 'F': 25,  # Email
        # 'G': 20,  # Class Name
        # 'H': 10,  # Status
        # 'I': 18,  # Guardian First Name
        # 'J': 18,  # Guardian Last Name
        # 'K': 20,  # Guardian Phone Number
        # 'L': 25,  # Guardian Email
        # 'M': 18,   # Guardian Relationship
        # 'N': 18,
    }

    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width

    # No pre-population with existing data to keep the template blank for new uploads

    # Prepare the response to download the file
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=student_upload_template.xlsx'
    wb.save(response)

    return response


@login_required(login_url='login')
def bulk_upload_students(request):
    if request.method == 'POST' and request.FILES.get('excel_file'):
        class_id = request.POST['enrolled_class']
        enrolled_class = SchoolClass.objects.get(id=class_id)
        excel_file = request.FILES['excel_file']

        # Check file typead
        if not excel_file.name.endswith('.xlsx'):
            messages.error(request, 'Please upload a valid Excel file (.xlsx)')
            return redirect('student_list')

        # Read the Excel file
        try:
            wb = openpyxl.load_workbook(excel_file)
            worksheet = wb.active
        except Exception as e:
            messages.error(request, f'Error reading Excel file: {str(e)}')
            return redirect('student_list')

        # Iterate over the rows in the Excel file
        for row in worksheet.iter_rows(min_row=2, values_only=True):  # Skipping the header row
            first_name, last_name, gender, = row



            
            student = Student.objects.create(
                first_name=first_name,
                last_name=last_name,
               
                gender=gender,
                enrolled_class=enrolled_class,

            )

            # Generate admission number in the required format if not already set
            if not student.admission_number:
                if student.admission_status == "admitted":
                    student.admission_number = f"GIIA-{datetime.now().year}-{student.id}"
                else:
                    student.admission_number = f"APP-{datetime.now().year}-{student.id}"
                student.save()


        messages.success(request, 'Students uploaded successfully!')
        return redirect('student_list')



    return render(request, 'src/student_list.html')






logger = logging.getLogger(__name__)

@login_required(login_url='login')
def not_admitted_students(request):
    not_admitted_students = Student.objects.filter(admission_status='not_admitted')

    if request.method == 'POST':
        print("Request POST data:", request.POST)
        print("Request FILES data:", request.FILES)

        if 'bulk_admit' in request.POST:  # Bulk admission
            excel_file = request.FILES.get('excel_file', None)
            if not excel_file:
                messages.error(request, 'No Excel file uploaded.')
                return redirect('not_admitted_students')

            if not excel_file.name.endswith('.xlsx'):
                messages.error(request, 'Please upload a valid Excel file (.xlsx)')
                return redirect('not_admitted_students')

            try:
                wb = openpyxl.load_workbook(excel_file)
                worksheet = wb.active

                for row in worksheet.iter_rows(min_row=2, values_only=True):  # Skipping the header row
                    admission_number = row[0]
                    class_name = row[2]  # Assuming class name is in the third column

                    try:
                        student = Student.objects.get(admission_number=admission_number)
                    except Student.DoesNotExist:
                        messages.error(request, f'Student with admission number {admission_number} not found.')
                        continue

                    if class_name:
                        enrolled_class, created = SchoolClass.objects.get_or_create(name=class_name, arm="A")
                        student.enrolled_class = enrolled_class
                    else:
                        messages.error(request, f'No class specified for admission number {admission_number}.')
                        continue

                    student.admission_status = 'admitted'
                    student.admitted_at = datetime.now()
                    student.admission_number = f"GIIA-{datetime.now().year}-{student.id}"
                    student.save()

                messages.success(request, 'Students have been admitted successfully using the Excel file.')
            except Exception as e:
                messages.error(request, f'Error processing the Excel file: {str(e)}')
            return redirect('not_admitted_students')

        elif 'admit_selected' in request.POST:  # Admit selected students
            student_ids = request.POST.getlist('student_ids')

            admitted_count = 0
            for student_id in student_ids:
                try:
                    student = Student.objects.get(id=student_id)
                    if student.enrolled_class is None:
                        messages.error(request, f'Student {student.first_name} {student.last_name} has no class assigned. Cannot admit without a class.')
                        continue

                    student.admission_status = 'admitted'
                    student.admission_number = f"GIIA-{datetime.now().year}-{student.id}"
                    student.admitted_at = datetime.now()
                    student.save()
                    admitted_count += 1
                except Student.DoesNotExist:
                    messages.error(request, f'Student with ID {student_id} not found.')
                    continue

            if admitted_count > 0:
                messages.success(request, f'{admitted_count} selected students have been admitted successfully!')
            else:
                messages.error(request, 'No students were admitted. Please check your selection.')

            return redirect('not_admitted_students')

    # Default GET request rendering
    return render(request, 'src/not_admitted_students.html', {'students': not_admitted_students})


@login_required(login_url='login')
def applicant_list(request):
    """
    Staff review + one-click admission queue for online admission
    applications (paid applications only - an abandoned/unpaid checkout
    never shows up here). Scoped to one session at a time (defaulting to the
    current one) since applicants pile up across admission cycles; switch
    via ?session=<id> to review a previous cycle. Once an applicant has been
    admitted (admit_applicant sets linked_student.admission_status to
    'admitted') they drop off this list for good - there's nothing left to
    review.
    """
    from admissions.models import Applicant
    from admissions.services import admit_applicant
    from django.urls import reverse

    sessions = Session.objects.all().order_by('-start_date')
    current_session = Session.objects.filter(current=True).first()
    session_param = request.GET.get('session') or request.POST.get('session')
    selected_session = (
        Session.objects.filter(id=session_param).first() if session_param else current_session
    )

    if request.method == 'POST' and 'admit_selected' in request.POST:
        applicant_ids = request.POST.getlist('applicant_ids')
        admitted_count = 0
        for applicant_id in applicant_ids:
            applicant = Applicant.objects.filter(id=applicant_id, application_fee_paid=True).first()
            if not applicant:
                continue
            class_id = request.POST.get(f'recommended_class_{applicant_id}')
            recommended_class = (
                SchoolClass.objects.filter(id=class_id).first() if class_id else applicant.desired_class
            )
            try:
                admit_applicant(applicant, recommended_class, request.user)
                admitted_count += 1
            except ValueError as e:
                messages.error(request, f'{applicant.first_name} {applicant.last_name}: {e}, skipped.')

        if admitted_count:
            messages.success(request, f'{admitted_count} applicant(s) admitted successfully.')

        redirect_url = reverse('applicant_list')
        if selected_session:
            redirect_url += f'?session={selected_session.id}'
        return redirect(redirect_url)

    if request.method == 'POST' and 'reject_single' in request.POST:
        applicant = get_object_or_404(Applicant, id=request.POST.get('applicant_id'))
        applicant.status = 'rejected'
        applicant.decided_by = request.user.get_full_name() or request.user.username
        applicant.decision_date = date.today()
        applicant.save()
        messages.success(request, f'{applicant.first_name} {applicant.last_name} rejected.')
        redirect_url = reverse('applicant_list')
        if selected_session:
            redirect_url += f'?session={selected_session.id}'
        return redirect(redirect_url)

    applicants = Applicant.objects.filter(application_fee_paid=True).exclude(
        linked_student__admission_status='admitted',
    ).select_related('desired_class', 'recommended_class', 'session', 'linked_student')

    if selected_session:
        applicants = applicants.filter(session=selected_session)

    status_filter = request.GET.get('status', '')
    if status_filter in dict(Applicant.STATUS_CHOICES):
        applicants = applicants.filter(status=status_filter)

    applicants = applicants.order_by('-created_at')

    # Admitted students for this same session, right here where admission
    # happens, so staff can generate/download a letter immediately instead
    # of hunting through the full (session-agnostic) Manage Students list.
    admitted_students = Student.objects.filter(admission_status='admitted').select_related('enrolled_class')
    if selected_session:
        admitted_students = admitted_students.filter(
            Q(applicant__session=selected_session) |
            Q(admitted_at__date__gte=selected_session.start_date, admitted_at__date__lte=selected_session.end_date)
        )
    admitted_students = admitted_students.distinct().order_by('-admitted_at')

    return render(request, 'src/applicant_list.html', {
        'applicants': applicants,
        'status_filter': status_filter,
        'status_choices': Applicant.STATUS_CHOICES,
        'sessions': sessions,
        'selected_session': selected_session,
        'school_classes': SchoolClass.objects.all().select_related('section'),
        'admitted_students': admitted_students,
    })


@login_required(login_url='login')
def export_applicants_excel(request):
    """
    Exports the online-applications queue to an .xlsx workbook, honoring the
    same filters as applicant_list (paid applications only, optionally
    narrowed by ?status=) so "download" always matches what's on screen.
    """
    from admissions.models import Applicant
    import pandas as pd
    from django.http import HttpResponse
    from io import BytesIO
    from datetime import datetime

    applicants = Applicant.objects.filter(application_fee_paid=True).select_related(
        'desired_class', 'recommended_class', 'session', 'linked_student',
    ).order_by('-created_at')

    status_filter = request.GET.get('status', '')
    if status_filter in dict(Applicant.STATUS_CHOICES):
        applicants = applicants.filter(status=status_filter)

    data = []
    for applicant in applicants:
        data.append({
            'App Number': applicant.app_number or '',
            'First Name': applicant.first_name,
            'Last Name': applicant.last_name,
            'Gender': applicant.get_gender_display() if applicant.gender else '',
            'Date of Birth': applicant.date_of_birth.strftime('%Y-%m-%d') if applicant.date_of_birth else '',
            'Desired Class': str(applicant.desired_class) if applicant.desired_class else '',
            'Recommended Class': str(applicant.recommended_class) if applicant.recommended_class else '',
            'Session': str(applicant.session) if applicant.session else '',
            'Status': applicant.get_status_display(),
            'Father Name': applicant.father_name,
            'Father Phone': applicant.father_phone,
            'Father Email': applicant.father_email,
            'Mother Name': applicant.mother_name,
            'Mother Phone': applicant.mother_phone,
            'Mother Email': applicant.mother_email,
            'Residential Address': applicant.residential_address,
            'Amount Paid': float(applicant.amount_paid) if applicant.amount_paid is not None else '',
            'Reference': applicant.reference,
            'Interview Date': applicant.interview_date.strftime('%Y-%m-%d') if applicant.interview_date else '',
            'Interviewer': applicant.interviewer_name,
            'Decided By': applicant.decided_by,
            'Decision Date': applicant.decision_date.strftime('%Y-%m-%d') if applicant.decision_date else '',
            'Linked Student Admission No.': applicant.linked_student.admission_number if applicant.linked_student else '',
            'Submitted': applicant.created_at.strftime('%Y-%m-%d %H:%M:%S') if applicant.created_at else '',
        })

    df = pd.DataFrame(data)

    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Applicants', index=False)

        # Auto-adjust column widths
        worksheet = writer.sheets['Applicants']
        for column in worksheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            worksheet.column_dimensions[column_letter].width = adjusted_width

    output.seek(0)

    filename = f"applicants_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required(login_url='login')
def applicant_detail(request, applicant_id):
    """
    Records the paper form's "FOR OFFICIAL USE ONLY" interview/recommendation
    step, and admits in one step via admit_applicant (same helper the bulk
    "Admit Selected" action on applicant_list uses) - creates the
    Guardian(s) + Student, generates the admission number, and sets
    admitted_at all at once instead of leaving a second Not Admitted
    Students queue step to finish later.
    """
    from admissions.models import Applicant
    from admissions.services import admit_applicant

    applicant = get_object_or_404(Applicant, id=applicant_id)

    if request.method == 'POST':
        if 'record_interview' in request.POST:
            applicant.interview_date = request.POST.get('interview_date') or None
            applicant.interviewer_name = request.POST.get('interviewer_name', '').strip()
            recommended_class_id = request.POST.get('recommended_class')
            applicant.recommended_class = (
                SchoolClass.objects.filter(id=recommended_class_id).first() if recommended_class_id else None
            )
            applicant.status = 'interviewed'
            applicant.save()
            messages.success(request, 'Interview recorded.')
            return redirect('applicant_detail', applicant_id=applicant.id)

        elif 'admit' in request.POST:
            class_id = request.POST.get('recommended_class')
            if class_id:
                recommended_class = SchoolClass.objects.filter(id=class_id).first()
            else:
                # No class picked on this submit (e.g. admitting straight
                # after a prior "Record Interview" without touching the
                # dropdown again) - honor whatever was recommended then.
                recommended_class = applicant.recommended_class or applicant.desired_class
            try:
                student = admit_applicant(applicant, recommended_class, request.user)
                messages.success(
                    request,
                    f'{student.first_name} {student.last_name} admitted - admission no. {student.admission_number}.',
                )
            except ValueError as e:
                messages.error(request, f'Could not admit: {e}.')
            return redirect('applicant_detail', applicant_id=applicant.id)

        elif 'reject' in request.POST:
            applicant.status = 'rejected'
            applicant.decided_by = request.user.get_full_name() or request.user.username
            applicant.decision_date = date.today()
            applicant.save()
            messages.success(request, 'Application rejected.')
            return redirect('applicant_list')

    return render(request, 'src/applicant_detail.html', {
        'applicant': applicant,
        'school_classes': SchoolClass.objects.all(),
    })


# src/views.py

@login_required(login_url='login')
def download_not_admitted_template(request):
    # Create an Excel workbook and sheet
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Not Admitted Students Template"

    # Define headers
    headers = ["Admission Number", "Name", "Class Name"]
    ws.append(headers)

    # Filter not admitted students and populate the Excel file
    not_admitted_students = Student.objects.filter(admission_status='not_admitted')
    for student in not_admitted_students:
        ws.append([
            student.admission_number,
            f"{student.first_name} {student.last_name}",
            student.enrolled_class.name if student.enrolled_class else ""  # Include class name if assigned
        ])

    # Prepare the response to download the file
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=not_admitted_students_template.xlsx'
    wb.save(response)

    return response







def generate_admission_letter(request, student_id):
    # Fetch student details
    student = get_object_or_404(Student, id=student_id)

    # Fetch school configuration (assuming only one configuration is needed)
    school_config = SchoolConfig.objects.first()

    if not school_config:
        messages.error(request, 'School configuration is missing. Please upload header and signature images.')
        return redirect('student_list')

    print(f"Student admission status: {student.admission_status}")

    if student.admission_status == 'admitted':
        # Create a response object and set the content type to PDF
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{student.first_name}_{student.last_name}_admission_letter.pdf"'

        # Create a canvas
        p = canvas.Canvas(response, pagesize=A4)
        width, height = A4

        # Paths to images
        header_image_path = os.path.join(settings.MEDIA_ROOT, school_config.header_image.name)
        signature_image_path = os.path.join(settings.MEDIA_ROOT, school_config.signature_image.name)

        # Debugging: Log the paths
        print(f"Header Image Path: {header_image_path}")
        print(f"Signature Image Path: {signature_image_path}")
        print(f"Header image exists: {os.path.exists(header_image_path)}")
        print(f"Signature image exists: {os.path.exists(signature_image_path)}")

        # Check if the image paths exist before proceeding
        if not os.path.exists(header_image_path):
            messages.error(request, 'Header image file is missing in media folder.')
            return redirect('student_list')

        if not os.path.exists(signature_image_path):
            messages.error(request, 'Signature image file is missing in media folder.')
            return redirect('student_list')

        # Add the school header image
        p.drawImage(header_image_path, x=1 * inch, y=height - 2.5 * inch, width=width - 2 * inch, height=2 * inch)

        # Add Date, Admission No, Session
        p.setFont("Helvetica-Bold", 12)
        p.drawString(1 * inch, height - 3.4 * inch, f"Date: {student.admitted_at.strftime('%Y-%m-%d')}")

        p.drawString(1 * inch, height - 3.6 * inch, f"Admission No: {student.admission_number}")
        p.drawString(1 * inch, height - 3.8 * inch, f"Admitted Class: {student.enrolled_class}")
        p.drawString(1 * inch, height - 4.0 * inch, f"Session: 2025/2026")

        # Add Provisional Admission Letter title
        p.setFont("Helvetica-Bold", 14)
        p.drawString(1 * inch, height - 4.2 * inch, "PROVISIONAL ADMISSION LETTER")

        # Add the student's name
        p.setFont("Helvetica", 12)
        p.drawString(1 * inch, height - 4.6 * inch, f"Name: {student.first_name} {student.last_name}")

        # Add the body of the letter
        p.drawString(1 * inch, height - 5.0 * inch, "1. We are pleased to inform you that, due to your success in the interview,")
        p.drawString(1 * inch, height - 5.2 * inch, "   you have been offered a provisional admission into the Great Insight International")
        p.drawString(1 * inch, height - 5.4 * inch, "   Academy, Zaria.")
        p.drawString(1 * inch, height - 5.8 * inch, "2. You are expected to report to the school on or before two weeks from the date of admission")
        p.drawString(1 * inch, height - 6.0 * inch, "   accompanied by the following:")
        p.drawString(1.2 * inch, height - 6.2 * inch, "i. evidence of payment")
        p.drawString(1.2 * inch, height - 6.4 * inch, "ii. a copy of admission letter")
        p.drawString(1.2 * inch, height - 6.6 * inch, "iii. birth certificate")
        p.drawString(1.2 * inch, height - 6.8 * inch, "iv. two recent passport sized photographs")
        p.drawString(1.2 * inch, height - 7.0 * inch, "v. a copy of blood group and genotype test results from a recognized government hospital")
        p.drawString(1.2 * inch, height - 7.2 * inch, "vi. a copy of transfer letter/evidence of last term school fees from previous school attended")

        p.drawString(1 * inch, height - 7.4 * inch, "Failure to comply will result in forfeiture of your admission.")
        
        p.drawString(1 * inch, height - 7.6 * inch, "3. Parents are kindly informed that seats on the school bus service are often quickly taken up, and as such, availability may not always be guaranteed")
        
        

        # Add the signature image
        p.drawImage(signature_image_path, x=1 * inch, y=height - 8.5 * inch, width=2 * inch, height=1 * inch)

        # Signature text below the signature image
        p.drawString(1 * inch, height - 9.0 * inch, "Ustz. Aliyu Ibrahim Yerima")
        p.drawString(1 * inch, height - 9.2 * inch, "Head of School")

        # Save and return the PDF
        p.showPage()
        p.save()

        return response

    messages.error(request, 'Student not admitted yet!')
    return redirect('student_list')




def generate_admission_letter(request, student_id):
    # Fetch student details
    student = get_object_or_404(Student, id=student_id)

    # Most recently uploaded school configuration - matches
    # download_single_result_pdf/download_all_results_pdf, which also use
    # .last() rather than .first(). There are multiple SchoolConfig rows in
    # the wild (header/signature re-uploaded over time), so .first() was
    # serving a stale 2024 header image instead of the current one.
    school_config = SchoolConfig.objects.last()

    if not school_config:
        messages.error(request, 'School configuration is missing. Please upload header and signature images.')
        return redirect('student_list')

    print(f"Student admission status: {student.admission_status}")

    if student.admission_status == 'admitted':
        # Create a response object and set the content type to PDF
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{student.first_name}_{student.last_name}_admission_letter.pdf"'

        # Create a canvas
        p = canvas.Canvas(response, pagesize=A4)
        width, height = A4

        # Paths to images
        header_image_path = os.path.join(settings.MEDIA_ROOT, school_config.header_image.name)
        signature_image_path = os.path.join(settings.MEDIA_ROOT, school_config.signature_image.name)

        # Debugging: Log the paths
        print(f"Header Image Path: {header_image_path}")
        print(f"Signature Image Path: {signature_image_path}")
        print(f"Header image exists: {os.path.exists(header_image_path)}")
        print(f"Signature image exists: {os.path.exists(signature_image_path)}")

        # Check if the image paths exist before proceeding
        if not os.path.exists(header_image_path):
            messages.error(request, 'Header image file is missing in media folder.')
            return redirect('student_list')

        if not os.path.exists(signature_image_path):
            messages.error(request, 'Signature image file is missing in media folder.')
            return redirect('student_list')

        # Add the school header image
        p.drawImage(header_image_path, x=1 * inch, y=height - 2.5 * inch, width=width - 2 * inch, height=2 * inch)

        # Bottom margin below which we start a fresh page rather than draw -
        # this is what was letting long content (a longer name/class string
        # wraps to extra lines) push the signature block off the bottom of
        # the page and get cut off instead of just flowing onto a page 2.
        BOTTOM_MARGIN = 1 * inch

        # Function to wrap long text, paginating automatically if it runs
        # past BOTTOM_MARGIN
        def draw_wrapped_string(canvas_obj, x, y, text, max_width, font_name="Helvetica", font_size=12):
            from reportlab.pdfbase.pdfmetrics import stringWidth

            def draw_line(line_text, y):
                if y < BOTTOM_MARGIN:
                    canvas_obj.showPage()
                    canvas_obj.setFont(font_name, font_size)
                    y = height - 1 * inch
                canvas_obj.drawString(x, y, line_text.strip())
                return y - line_height

            words = text.split(" ")
            line = ""
            for word in words:
                if stringWidth(line + word, font_name, font_size) < max_width:
                    line += word + " "
                else:
                    y = draw_line(line, y)
                    line = word + " "
            if line:
                y = draw_line(line, y)
            return y

        def ordinal(n):
            if 11 <= n % 100 <= 13:
                suffix = 'th'
            else:
                suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
            return f"{n}{suffix}"

        line_height = 0.25 * inch

        current_session = Session.objects.filter(current=True).first()
        session_name = current_session.name if current_session else '2026/2027'
        letter_date = student.admitted_at if student.admitted_at else timezone.now()
        formatted_date = f"{ordinal(letter_date.day)} {letter_date.strftime('%B %Y')}"
        registration_deadline = "31st August 2026"

        # Date, top right
        p.setFont("Helvetica", 11)
        p.drawRightString(width - 1 * inch, height - 2.9 * inch, formatted_date)

        # Title
        p.setFont("Helvetica-Bold", 13)
        p.drawCentredString(width / 2, height - 3.3 * inch, f"OFFER OF ADMISSION - SESSION {session_name}")

        # Salutation
        p.setFont("Helvetica", 12)
        p.drawString(1 * inch, height - 3.7 * inch, "Dear Parent / Guardian,")

        # Body paragraphs, exactly matching the school's approved offer-letter wording
        body_paragraphs = [
            f"Following the placement assessment and interview, I am pleased to offer "
            f"{student.first_name} {student.last_name} a place at Great Insight International Academy "
            f"in {student.enrolled_class or 'the recommended class'} for the {session_name} academic session.",

            f"To accept this offer, please complete the following on or before {registration_deadline}:",

            "1. Report to the school on weekdays any time from 10am to 4pm to complete documentation and "
            "settle school fees.",

            "2. Present the following for verification: A copy of this admission letter, birth certificate, "
            "two recent passport photographs, blood group and genotype results from a recognized government "
            "hospital, and a transfer letter or evidence of last term's fees paid at the previous school.",

            f"This offer lapses if registration is not completed by {registration_deadline}, and the place "
            "will be released to a waitlisted applicant.",

            "Please note that provision of school transportation cannot be guaranteed and will depend on "
            "seat availability on the relevant bus route.",

            "We look forward to welcoming your family to GIIA.",
        ]

        y_position = height - 4.1 * inch
        p.setFont("Helvetica", 12)
        for paragraph in body_paragraphs:
            y_position = draw_wrapped_string(p, 1 * inch, y_position, paragraph, max_width=width - 2 * inch)
            y_position -= line_height * 0.5

        # The whole "Yours faithfully" + signature image + name/title block
        # needs to land together - if there isn't room for all of it above
        # the bottom margin, start a fresh page rather than let it spill off.
        #
        # drawImage's y is the image's BOTTOM-left corner, so a 1in-tall
        # image needs its bottom placed a full 1in *plus* a clear gap below
        # the "Yours faithfully," baseline - otherwise the image's top edge
        # lands back above that baseline and draws right over the text
        # (which is exactly what a too-small gap here was doing).
        SIGNATURE_IMAGE_HEIGHT = 1 * inch
        GAP_BELOW_TEXT_TO_IMAGE = 0.3 * inch
        GAP_BELOW_IMAGE_TO_NAME = 0.25 * inch
        SIGNATURE_BLOCK_HEIGHT = GAP_BELOW_TEXT_TO_IMAGE + SIGNATURE_IMAGE_HEIGHT + GAP_BELOW_IMAGE_TO_NAME + line_height
        if y_position - SIGNATURE_BLOCK_HEIGHT < BOTTOM_MARGIN:
            p.showPage()
            p.setFont("Helvetica", 12)
            y_position = height - 1 * inch

        p.drawString(1 * inch, y_position, "Yours faithfully,")
        y_position -= (GAP_BELOW_TEXT_TO_IMAGE + SIGNATURE_IMAGE_HEIGHT)

        # Add the signature image
        p.drawImage(signature_image_path, x=1 * inch, y=y_position, width=2 * inch, height=SIGNATURE_IMAGE_HEIGHT)

        # Signature text below the signature image
        p.drawString(1 * inch, y_position - GAP_BELOW_IMAGE_TO_NAME, "Ustz. Aliyu Ibrahim Yerima")
        p.drawString(1 * inch, y_position - GAP_BELOW_IMAGE_TO_NAME - line_height, "Head of School")

        # Save and return the PDF
        p.showPage()
        p.save()

        return response

    messages.error(request, 'Student not admitted yet!')
    return redirect('student_list')




def admitted_students(request):
    """
    Public parent-facing lookup, deliberately search-only rather than a
    browsable list - it used to dump every recently-admitted child's name,
    admission number and class to anyone hitting this URL with no login at
    all. Now it only ever returns rows for a name/phone a visitor already
    typed in, and only from the current admission session's admitted
    students. A student counts as "this session" if either their online
    application belongs to it, or (for students added/admitted outside the
    online-application flow) they were admitted within its date range.
    """
    session = Session.objects.filter(current=True).first()

    query = request.GET.get('q', '').strip()
    results = []
    if query:
        admitted_qs = Student.objects.filter(admission_status='admitted').select_related('enrolled_class')
        if session:
            admitted_qs = admitted_qs.filter(
                Q(applicant__session=session) |
                Q(admitted_at__date__gte=session.start_date, admitted_at__date__lte=session.end_date)
            )

        name_q = Q()
        for word in query.split():
            name_q &= (Q(first_name__icontains=word) | Q(last_name__icontains=word))

        results = admitted_qs.filter(
            name_q | Q(phone_number__icontains=query) | Q(guardians__phone_number__icontains=query)
        ).distinct().order_by('first_name', 'last_name')

    if request.method == 'POST' and 'generate_admission_letter' in request.POST:
        student_id = request.POST.get('student_id')
        source = request.POST.get('source')

        try:
            student = Student.objects.get(id=student_id)

            # Check if feedback already exists
            how_you_find_us, created = HowYouFindUs.objects.get_or_create(student=student)
            if not created:
                # If feedback already exists, skip updating and proceed to admission letter generation
                messages.info(request, 'You have already submitted feedback. Generating admission letter.')
                return redirect('generate_admission_letter', student_id=student_id)

            # If no feedback exists, update with new source information
            how_you_find_us.source = source
            how_you_find_us.save()

            # Redirect to generate the admission letter
            return redirect('generate_admission_letter', student_id=student_id)

        except Student.DoesNotExist:
            messages.error(request, 'Student not found.')

    return render(request, 'src/admitted_students.html', {
        'query': query,
        'results': results,
        'session': session,
        'school_config': SchoolConfig.objects.last(),  # same header image the result views use
    })





@login_required(login_url='login')
def subject_list(request):
    subjects = Subject.objects.all()
    return render(request, 'src/subject_list.html', {'subjects': subjects})
@login_required(login_url='login')
def subject_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        description = request.POST.get('description')
        Subject.objects.create(name=name, description=description)
        return redirect('subject_list')
    return render(request, 'src/subject_form.html')
@login_required(login_url='login')
def subject_update(request, pk):
    subject = get_object_or_404(Subject, pk=pk)
    if request.method == 'POST':
        subject.name = request.POST.get('name')
        subject.description = request.POST.get('description')
        subject.save()
        return redirect('subject_list')
    return render(request, 'src/subject_form.html', {'subject': subject})
@login_required(login_url='login')
def subject_delete(request, pk):
    subject = get_object_or_404(Subject, pk=pk)
    if request.method == 'POST':
        subject.delete()
        return redirect('subject_list')
    return render(request, 'src/subject_confirm_delete.html', {'subject': subject})

# Session CRUD
@login_required(login_url='login')
def session_list(request):
    sessions = Session.objects.all()
    return render(request, 'src/session_list.html', {'sessions': sessions})
@login_required(login_url='login')
def _clean_midterm_max_score(request):
    """Validated against the defined keys in src/midterm_grading.py, so a
    session can't end up with a max score that has no achievement bands -
    every mid-term report for it would fail to render."""
    from src.midterm_grading import get_midterm_bands

    raw = request.POST.get('midterm_max_score', '20')
    try:
        value = int(raw)
        get_midterm_bands(value)
    except (TypeError, ValueError):
        return None, f'"{raw}" is not a valid mid-term max score - add a key for it in src/midterm_grading.py first.'
    return value, None


def session_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        current = request.POST.get('current') == 'on'
        midterm_max_score, error = _clean_midterm_max_score(request)
        if error:
            messages.error(request, error)
            return render(request, 'src/session_form.html')
        Session.objects.create(
            name=name, start_date=start_date, end_date=end_date, current=current,
            midterm_max_score=midterm_max_score,
        )
        return redirect('session_list')
    return render(request, 'src/session_form.html')
@login_required(login_url='login')
def session_update(request, pk):
    session = get_object_or_404(Session, pk=pk)
    if request.method == 'POST':
        midterm_max_score, error = _clean_midterm_max_score(request)
        if error:
            messages.error(request, error)
            return render(request, 'src/session_form.html', {'session': session})
        session.name = request.POST.get('name')
        session.start_date = request.POST.get('start_date')
        session.end_date = request.POST.get('end_date')
        session.current = request.POST.get('current') == 'on'
        session.midterm_max_score = midterm_max_score
        session.save()
        return redirect('session_list')
    return render(request, 'src/session_form.html', {'session': session})
@login_required(login_url='login')
def session_delete(request, pk):
    session = get_object_or_404(Session, pk=pk)
    if request.method == 'POST':
        session.delete()
        return redirect('session_list')
    return render(request, 'src/session_confirm_delete.html', {'session': session})

# Term CRUD
@login_required(login_url='login')
def term_list(request):
    terms = Term.objects.all()
    return render(request, 'src/term_list.html', {'terms': terms})
@login_required(login_url='login')
def term_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        session_id = request.POST.get('session')
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        session = get_object_or_404(Session, pk=session_id)
        Term.objects.create(
            name=name, session=session, start_date=start_date, end_date=end_date,
            next_term_resupmtion=request.POST.get('next_term_resupmtion') or None,
        )
        return redirect('term_list')
    sessions = Session.objects.all()
    return render(request, 'src/term_form.html', {'sessions': sessions})
@login_required(login_url='login')
def term_update(request, pk):
    term = get_object_or_404(Term, pk=pk)
    if request.method == 'POST':
        term.name = request.POST.get('name')
        session_id = request.POST.get('session')
        term.start_date = request.POST.get('start_date')
        term.end_date = request.POST.get('end_date')
        term.next_term_resupmtion = request.POST.get('next_term_resupmtion') or None
        term.session = get_object_or_404(Session, pk=session_id)
        term.save()
        return redirect('term_list')
    sessions = Session.objects.all()
    return render(request, 'src/term_form.html', {'term': term, 'sessions': sessions})
@login_required(login_url='login')
def term_delete(request, pk):
    term = get_object_or_404(Term, pk=pk)
    if request.method == 'POST':
        term.delete()
        return redirect('term_list')
    return render(request, 'src/term_confirm_delete.html', {'term': term})

# System Settings: one page for the things that appear on every report sheet
# (current session, term closing/resumption dates, header & signature images).
@login_required(login_url='login')
def system_settings(request):
    sessions = Session.objects.order_by('-start_date')
    current_session = Session.objects.filter(current=True).first()
    school_config = SchoolConfig.objects.last()

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'session':
            session = get_object_or_404(Session, pk=request.POST.get('current_session'))
            session.current = True
            session.save()  # Session.save() un-flags every other session
            messages.success(request, f"Current session set to {session.name}.")

        elif action == 'terms':
            errors = []
            with transaction.atomic():
                for term in Term.objects.filter(session=current_session):
                    start = parse_date(request.POST.get(f'start_date_{term.pk}', '') or '')
                    end = parse_date(request.POST.get(f'end_date_{term.pk}', '') or '')
                    resumption_raw = request.POST.get(f'resumption_{term.pk}', '')
                    resumption = parse_date(resumption_raw) if resumption_raw else None
                    if not start or not end:
                        errors.append(f"{term.name}: start and closing dates are required.")
                        continue
                    if end < start:
                        errors.append(f"{term.name}: closing date is before the start date.")
                        continue
                    if resumption and resumption <= end:
                        errors.append(f"{term.name}: resumption date must be after the closing date.")
                        continue
                    term.start_date, term.end_date, term.next_term_resupmtion = start, end, resumption
                    term.save()
            for error in errors:
                messages.error(request, error)
            if not errors:
                messages.success(request, "Term dates saved.")

        elif action == 'images':
            header = request.FILES.get('header_image')
            signature = request.FILES.get('signature_image')
            if school_config is None and not (header and signature):
                messages.error(request, "Upload both a header image and a signature image the first time.")
            elif header or signature:
                config = school_config or SchoolConfig()
                if header:
                    config.header_image = header
                if signature:
                    config.signature_image = signature
                config.save()
                messages.success(request, "Report images updated.")
            else:
                messages.error(request, "Choose an image to upload.")

        return redirect('system_settings')

    terms = Term.objects.filter(session=current_session).order_by('start_date') if current_session else []
    return render(request, 'src/system_settings.html', {
        'sessions': sessions,
        'current_session': current_session,
        'terms': terms,
        'school_config': school_config,
    })


# SchoolClass CRUD
@login_required(login_url='login')
def schoolclass_list(request):
    classes = SchoolClass.objects.all()
    return render(request, 'src/schoolclass_list.html', {'classes': classes})
@login_required(login_url='login')
def schoolclass_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        description = request.POST.get('description')
        level = request.POST.get('level')
        arm = request.POST.get('arm')
        SchoolClass.objects.create(name=name, description=description, level=level, arm=arm)
        return redirect('schoolclass_list')
    return render(request, 'src/schoolclass_form.html')
@login_required(login_url='login')
def schoolclass_update(request, pk):
    schoolclass = get_object_or_404(SchoolClass, pk=pk)
    if request.method == 'POST':
        schoolclass.name = request.POST.get('name')
        schoolclass.description = request.POST.get('description')
        schoolclass.level = request.POST.get('level')
        schoolclass.arm = request.POST.get('arm')
        schoolclass.save()
        return redirect('schoolclass_list')
    return render(request, 'src/schoolclass_form.html', {'schoolclass': schoolclass})
@login_required(login_url='login')
def schoolclass_delete(request, pk):
    schoolclass = get_object_or_404(SchoolClass, pk=pk)
    if request.method == 'POST':
        schoolclass.delete()
        return redirect('schoolclass_list')
    return render(request, 'src/schoolclass_confirm_delete.html', {'schoolclass': schoolclass})

# FeeStructure CRUD
@login_required(login_url='login')
def feestructure_list(request):
    feestructures = FeeStructure.objects.all()
    return render(request, 'src/feestructure_list.html', {'feestructures': feestructures})


@login_required(login_url='login')
def feestructure_create(request):
    if request.method == "POST":
        FeeStructure.objects.create(
            section=get_object_or_404(Section, pk=request.POST.get("section")),
            session=get_object_or_404(Session, pk=request.POST.get("session")),
            term_group=request.POST.get("term_group"),
            student_type=request.POST.get("student_type"),
            transport=request.POST.get("transport") == "true",
            total_amount=Decimal(request.POST.get("total_amount")),
            description=request.POST.get("description"),
        )
        return redirect("feestructure_list")

    return render(request, "src/feestructure_form.html", {
        "sections": Section.objects.all(),
        "sessions": Session.objects.all(),
        "FeeStructure": FeeStructure,   # 🔑 THIS IS THE KEY
    })


@login_required(login_url='login')
def feestructure_update(request, pk):
    feestructure = get_object_or_404(FeeStructure, pk=pk)

    if request.method == "POST":
        feestructure.section = get_object_or_404(Section, pk=request.POST.get("section"))
        feestructure.session = get_object_or_404(Session, pk=request.POST.get("session"))
        feestructure.term_group = request.POST.get("term_group")
        feestructure.student_type = request.POST.get("student_type")
        feestructure.transport = request.POST.get("transport") == "true"
        feestructure.total_amount = Decimal(request.POST.get("total_amount"))
        feestructure.description = request.POST.get("description")
        feestructure.save()
        return redirect("feestructure_list")

    return render(request, "src/feestructure_form.html", {
        "feestructure": feestructure,
        "sections": Section.objects.all(),
        "sessions": Session.objects.all(),
        "FeeStructure": FeeStructure,   # 🔑 SAME HERE
    })



@login_required(login_url='login')
def feestructure_delete(request, pk):
    feestructure = get_object_or_404(FeeStructure, pk=pk)
    if request.method == 'POST':
        feestructure.delete()
        return redirect('feestructure_list')
    return render(request, 'src/feestructure_confirm_delete.html', {'feestructure': feestructure})

# Payment CRUD


from decimal import Decimal
from django.utils.timezone import now
from django.db.models import Sum, Q, OuterRef, Subquery

@login_required(login_url='login')
def payment_list(request):
    today = now().date()

    payments = Payment.objects.select_related(
        "student",
        "student__enrolled_class",
        "fee_structure",
        "other_fee",
        "session",
        "term",
        "payment_batch",
    ).prefetch_related("line_items")

    # 🔹 DEFAULT: today’s payments only
    if not request.GET:
        payments = payments.filter(payment_date=today)

    # Lookups
    students = Student.objects.all()
    schoolclasses = SchoolClass.objects.all()
    other_fees = OtherFeeStructure.objects.all()
    
    # Get unique fee components by name - FIXED for SQLite
    # Instead of using distinct('name'), we'll get all components and then use Python to get unique names
    all_components = FeeComponent.objects.select_related("fee_structure").all()
    unique_component_names = {}
    for comp in all_components:
        if comp.name not in unique_component_names:
            unique_component_names[comp.name] = comp
    components = list(unique_component_names.values())
    
    sessions = Session.objects.all()

    # Filters
    start_date = request.GET.get("start_date")
    end_date = request.GET.get("end_date")
    session_id = request.GET.get("session")
    term_id = request.GET.get("term")

    # Terms scoped to the selected session once one is picked (sessions
    # share term names, e.g. two different "First Term" rows) - see
    # class_fee_compliance. Session here is optional ("All Sessions"), so
    # unlike that required-fields page, no session picked just means every
    # term stays listed rather than forcing a session choice first.
    terms = Term.objects.filter(session_id=session_id).order_by("id") if session_id else Term.objects.all()
    class_id = request.GET.get("class")  # New class filter
    other_fee_id = request.GET.get("other_fee")
    component_name = request.GET.get("component")  # Changed from component_id to component_name
    item_type = request.GET.get("item_type")  # PaymentLineItem.category - filters the list, unlike component_name below
    payment_method = request.GET.get("payment_method")
    status = request.GET.get("status")
    reference_id = request.GET.get("reference_id")
    
    # Check if export is requested
    export_excel = request.GET.get("export_excel") == "true"

    # Apply date range filter
    if start_date and end_date:
        payments = payments.filter(payment_date__range=[start_date, end_date])

    # Apply session filter
    if session_id:
        payments = payments.filter(session_id=session_id)

    # Apply term filter
    if term_id:
        payments = payments.filter(term_id=term_id)

    # Apply class filter (filter by student's enrolled class)
    if class_id:
        payments = payments.filter(student__enrolled_class_id=class_id)

    # Apply payment method filter
    if payment_method:
        payments = payments.filter(payment_method=payment_method)

    # Apply status filter
    if status:
        payments = payments.filter(status=status)

    # Apply other fee filter
    if other_fee_id:
        payments = payments.filter(other_fee_id=other_fee_id)

    # Apply reference ID filter
    if reference_id:
        payments = payments.filter(transaction_reference=reference_id)

    # ======================================================
    # 🔹 ITEM TYPE FILTER (uniform, transportation, tuition, ...)
    # ======================================================
    # Filters by PaymentLineItem.category so a payment shows up here even
    # when the item was paid as part of a bundled school-fees payment, not
    # just when it was its own standalone Other Fee payment. Unlike the
    # component_name/component_report below, this actually filters the
    # visible list instead of switching the page into a report.
    item_type_amount_subquery = None
    if item_type:
        payments = payments.filter(line_items__category=item_type).distinct()
        item_type_amount_subquery = (
            PaymentLineItem.objects
            .filter(payment=OuterRef("pk"), category=item_type)
            .values("payment")
            .annotate(total=Sum("amount"))
            .values("total")
        )
        payments = payments.annotate(item_type_amount=Subquery(item_type_amount_subquery))

    # ======================================================
    # 🔹 FEE COMPONENT EARNINGS MODE
    # ======================================================
    component_report = None

    if component_name:
        # Get all fee components with this name
        components_with_name = FeeComponent.objects.filter(name=component_name)
        
        if components_with_name.exists():
            component_report = {
                "component_name": component_name,
                "gross": Decimal("0.00"),
                "waived": Decimal("0.00"),
                "net": Decimal("0.00"),
            }

            # Get paid school-fee payments that include this component
            # Filter by component name across all fee structures
            component_payments = payments.filter(
                status="paid",
                fee_structure__components__name=component_name
            ).distinct()

            # Apply term and session filters if they exist (already in payments queryset)
            # The class filter is already applied to payments above
            
            for payment in component_payments:
                fee = payment.fee_structure
                if not fee or fee.total_amount <= 0:
                    continue

                # Calculate the share for this specific component
                # Get the component amount from the fee structure
                component_amount = fee.components.filter(name=component_name).first()
                if component_amount:
                    ratio = payment.amount_paid / fee.total_amount
                    component_share = (ratio * component_amount.amount).quantize(Decimal("0.01"))
                    
                    component_report["gross"] += component_share

                    # 🔹 Tuition-only waiver handling
                    if component_name.lower() == "tuition":
                        waived = Payment.objects.filter(
                            payment_batch=payment.payment_batch,
                            payment_method="waiver"
                        ).aggregate(
                            total=Sum("amount_paid")
                        )["total"] or Decimal("0.00")

                        if waived > 0:
                            waived_ratio = (waived / fee.total_amount) * component_amount.amount
                            waived_ratio = waived_ratio.quantize(Decimal("0.01"))
                            component_report["waived"] += waived_ratio

            component_report["net"] = (
                component_report["gross"] - component_report["waived"]
            )
        else:
            # Component name not found
            component_report = None

    # ======================================================
    # 🔹 NORMAL TOTAL
    # ======================================================
    total_sum = payments.aggregate(
        total=Sum("amount_paid")
    )["total"] or Decimal("0.00")

    # When filtering by item type, amount_paid on a bundled school-fees
    # payment is the whole bundle, not just this item - item_type_total is
    # the sum of the matched line items instead, i.e. what was actually paid
    # for this item type specifically.
    item_type_total = None
    if item_type:
        item_type_total = payments.aggregate(
            total=Sum("item_type_amount")
        )["total"] or Decimal("0.00")

    # ======================================================
    # 🔹 EXPORT TO EXCEL
    # ======================================================
    if export_excel:
        return export_payments_to_excel(payments, request, component_report)

    return render(request, "src/payment_list.html", {
        "payments": payments,
        "students": students,
        "schoolclasses": schoolclasses,
        "other_fees": other_fees,
        "components": components,
        "sessions": sessions,
        "terms": terms,
        "total_sum": total_sum,
        "item_type": item_type,
        "item_type_choices": FEE_ITEM_CATEGORY_CHOICES,
        "item_type_total": item_type_total,
        "component_report": component_report,
    })


def export_payments_to_excel(payments, request, component_report=None):
    """
    Export filtered payments to Excel file
    """
    import pandas as pd
    from django.http import HttpResponse
    from io import BytesIO
    from datetime import datetime
    
    # Create data list
    data = []
    
    if component_report:
        # Export component report
        data.append({
            'Report Type': 'Fee Component Earnings Report',
            'Component': component_report['component_name'],
            'Gross Collected': float(component_report['gross']),
            'Waived Amount': float(component_report['waived']),
            'Net Collected': float(component_report['net']),
            'Generated On': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        })
    else:
        # Export payments list
        for payment in payments:
            # Get component names if it's a school fee payment
            components_list = []
            if payment.fee_structure:
                components_list = [comp.name for comp in payment.fee_structure.components.all()]
            
            data.append({
                'Payment ID': payment.id,
                'Student Name': str(payment.student),
                'Admission Number': payment.student.admission_number or '',
                'Class': str(payment.student.enrolled_class) if payment.student.enrolled_class else '',
                'Amount Paid': float(payment.amount_paid),
                'Batch Reference': payment.payment_batch.reference if payment.payment_batch else '',
                'Payment Type': 'School Fee' if payment.fee_structure else (payment.other_fee.name if payment.other_fee else ''),
                'Components/Fee Name': ', '.join(components_list) if components_list else (payment.other_fee.name if payment.other_fee else ''),
                'Payment Method': payment.payment_method.title(),
                'Status': payment.status.title(),
                'Payment Date': payment.payment_date.strftime('%Y-%m-%d') if payment.payment_date else '',
                'Term': payment.term.name if payment.term else '',
                'Session': payment.session.name if payment.session else '',
                'Transaction Reference': payment.transaction_reference or '',
            })
    
    # Create DataFrame
    df = pd.DataFrame(data)
    
    # Create Excel file
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Payments Report', index=False)
        
        # Auto-adjust column widths
        worksheet = writer.sheets['Payments Report']
        for column in worksheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            worksheet.column_dimensions[column_letter].width = adjusted_width
    
    output.seek(0)
    
    # Create HTTP response
    filename = f"payments_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response


@login_required(login_url='login')
def payment_create(request):
    if request.method == 'POST':
        student_id = request.POST.get('student')
        fee_structure_id = request.POST.get('fee_structure')
        amount_paid = request.POST.get('amount_paid')
        payment_method = request.POST.get('payment_method')
        status = request.POST.get('status')
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        fee_structure = get_object_or_404(FeeStructure, pk=fee_structure_id)
        session = get_object_or_404(Session, pk=session_id)
        term = get_object_or_404(Term, pk=term_id)
        student = get_object_or_404(Student, pk=student_id)
        from wallet.services.payment_line_item_service import create_line_items_for_payment
        with transaction.atomic():
            payment = Payment.objects.create(
                student=student,
                fee_structure=fee_structure,
                amount_paid=amount_paid,
                payment_method=payment_method,
                status=status,
                session=session,
                term=term
            )
            create_line_items_for_payment(payment)
        return redirect('payment_list')
    fee_structures = FeeStructure.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()
    students = Student.objects.all()
    return render(request, 'src/payment_form.html', {'fee_structures': fee_structures, 'sessions': sessions, 'terms': terms, 'students': students})

@login_required(login_url='login')
def payment_update(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    if request.method == 'POST':
        student_id = request.POST.get('student')
        fee_structure_id = request.POST.get('fee_structure')
        payment.amount_paid = request.POST.get('amount_paid')
        payment.payment_method = request.POST.get('payment_method')
        payment.status = request.POST.get('status')
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        payment.fee_structure = get_object_or_404(FeeStructure, pk=fee_structure_id)
        payment.session = get_object_or_404(Session, pk=session_id)
        payment.term = get_object_or_404(Term, pk=term_id)
        payment.student = get_object_or_404(Student, pk=student_id)
        from wallet.services.payment_line_item_service import create_line_items_for_payment
        with transaction.atomic():
            payment.save()
            # amount/fee_structure may have changed - line items are derived
            # data, so they're rebuilt from scratch rather than patched.
            create_line_items_for_payment(payment)
        return redirect('payment_list')  # Use the name of the URL pattern

    fee_structures = FeeStructure.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()
    students = Student.objects.all()
    return render(request, 'src/payment_form.html', {
        'payment': payment,
        'fee_structures': fee_structures,
        'sessions': sessions,
        'terms': terms,
        'students': students
    })
@login_required(login_url='login')
def payment_delete(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    if request.method == 'POST':
        payment.delete()
        return redirect('payment_list')
    return render(request, 'src/payment_confirm_delete.html', {'payment': payment})

@login_required(login_url='login')
def payment_export_excel(request):
    payments = Payment.objects.all()

    # Apply filters (similar to `payment_list` view)
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    student_id = request.GET.get('student')
    school_class_id = request.GET.get('school_class')
    fee_structure_id = request.GET.get('fee_structure')
    payment_method = request.GET.get('payment_method')
    status = request.GET.get('status')
    session_id = request.GET.get('session')

    if start_date and end_date:
        payments = payments.filter(payment_date__range=[start_date, end_date])
    if student_id:
        payments = payments.filter(student_id=student_id)
    if school_class_id:
        payments = payments.filter(student__schoolclass__id=school_class_id)
    if fee_structure_id:
        payments = payments.filter(fee_structure_id=fee_structure_id)
    if payment_method:
        payments = payments.filter(payment_method=payment_method)
    if status:
        payments = payments.filter(status=status)
    if session_id:
        payments = payments.filter(session_id=session_id)

    # Calculate the total amount of filtered payments
    total_amount = payments.aggregate(total=Sum('amount_paid'))['total'] or 0

    # Create an Excel file
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = 'Payments'

    # Write header
    headers = ['ID', 'Admission Number', 'Student', 'Amount Paid', 'Date', 'Status', 'Method', 'Term', 'Session']
    worksheet.append(headers)

    # Write data
    for payment in payments:
        worksheet.append([
            payment.id,
            payment.student.admission_number,  # Assuming 'admission_number' is a field on the Student model
            str(payment.student),
            payment.amount_paid,
            payment.payment_date.strftime('%Y-%m-%d'),
            payment.status,
            payment.payment_method,
            payment.term.name,
            payment.session.name,
        ])

    # Append the total amount at the bottom
    worksheet.append([])
    worksheet.append(['', '', 'Total', total_amount])

    # Prepare response
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=filtered_payments.xlsx'
    workbook.save(response)

    return response




# Category Views
@login_required(login_url='login')
def category_list(request):
    categories = Category.objects.all()
    return render(request, 'src/category_list.html', {'categories': categories})

@login_required(login_url='login')
def category_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        description = request.POST.get('description')
        Category.objects.create(name=name, description=description)
        return redirect('category_list')
    return render(request, 'src/category_form.html')


@login_required(login_url='login')
def category_update(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == 'POST':
        category.name = request.POST.get('name')
        category.description = request.POST.get('description')
        category.save()
        return redirect('category_list')
    return render(request, 'src/category_form.html', {'category': category})


@login_required(login_url='login')
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == 'POST':
        category.delete()
        return redirect('category_list')
    return render(request, 'src/category_confirm_delete.html', {'category': category})

# Supplier Views

@login_required(login_url='login')
def supplier_list(request):
    suppliers = Supplier.objects.all()
    return render(request, 'src/supplier_list.html', {'suppliers': suppliers})


@login_required(login_url='login')
def supplier_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        contact_email = request.POST.get('contact_email')
        contact_phone = request.POST.get('contact_phone')
        address = request.POST.get('address')
        Supplier.objects.create(name=name, contact_email=contact_email, contact_phone=contact_phone, address=address)
        return redirect('supplier_list')
    return render(request, 'src/supplier_form.html')


@login_required(login_url='login')
def supplier_update(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == 'POST':
        supplier.name = request.POST.get('name')
        supplier.contact_email = request.POST.get('contact_email')
        supplier.contact_phone = request.POST.get('contact_phone')
        supplier.address = request.POST.get('address')
        supplier.save()
        return redirect('supplier_list')
    return render(request, 'src/supplier_form.html', {'supplier': supplier})


@login_required(login_url='login')
def supplier_delete(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == 'POST':
        supplier.delete()
        return redirect('supplier_list')
    return render(request, 'src/supplier_confirm_delete.html', {'supplier': supplier})

# Item Views
@login_required(login_url='login')
def item_list(request):
    items = Item.objects.all()
    return render(request, 'src/item_list.html', {'items': items})


@login_required(login_url='login')
def item_create(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        category_id = request.POST.get('category')
        description = request.POST.get('description')
        quantity_in_stock = request.POST.get('quantity_in_stock')
        reorder_level = request.POST.get('reorder_level')
        expiry_date = request.POST.get('expiry_date')

        category = Category.objects.get(pk=category_id) if category_id else None

        Item.objects.create(name=name, category=category, description=description,
                            quantity_in_stock=quantity_in_stock, reorder_level=reorder_level,
                            expiry_date=expiry_date)
        return redirect('item_list')
    categories = Category.objects.all()
    return render(request, 'src/item_form.html', {'categories': categories})


@login_required(login_url='login')
def item_update(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if request.method == 'POST':
        item.name = request.POST.get('name')
        category_id = request.POST.get('category')
        item.description = request.POST.get('description')
        item.quantity_in_stock = request.POST.get('quantity_in_stock')
        item.reorder_level = request.POST.get('reorder_level')
        item.expiry_date = request.POST.get('expiry_date')

        item.category = Category.objects.get(pk=category_id) if category_id else None
        item.save()
        return redirect('item_list')
    categories = Category.objects.all()
    return render(request, 'src/item_form.html', {'item': item, 'categories': categories})


@login_required(login_url='login')
def item_delete(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if request.method == 'POST':
        item.delete()
        return redirect('item_list')
    return render(request, 'src/item_confirm_delete.html', {'item': item})

# InventoryTransaction Views
@login_required(login_url='login')
def transaction_list(request):
    transactions = InventoryTransaction.objects.all()
    return render(request, 'src/transaction_list.html', {'transactions': transactions})


@login_required(login_url='login')
def transaction_create(request):
    if request.method == 'POST':
        item_id = request.POST.get('item')
        transaction_type = request.POST.get('transaction_type')
        quantity = request.POST.get('quantity')
        description = request.POST.get('description')

        item = Item.objects.get(pk=item_id)
        InventoryTransaction.objects.create(item=item, transaction_type=transaction_type,
                                            quantity=quantity, description=description)
        return redirect('transaction_list')
    items = Item.objects.all()
    return render(request, 'src/transaction_form.html', {'items': items})


@login_required(login_url='login')
def transaction_update(request, pk):
    transaction = get_object_or_404(InventoryTransaction, pk=pk)
    if request.method == 'POST':
        transaction_type = request.POST.get('transaction_type')
        quantity = request.POST.get('quantity')
        description = request.POST.get('description')

        transaction.transaction_type = transaction_type
        transaction.quantity = quantity
        transaction.description = description
        transaction.save()
        return redirect('transaction_list')
    items = Item.objects.all()
    return render(request, 'src/transaction_form.html', {'transaction': transaction, 'items': items})


@login_required(login_url='login')
def transaction_delete(request, pk):
    transaction = get_object_or_404(InventoryTransaction, pk=pk)
    if request.method == 'POST':
        transaction.delete()
        return redirect('transaction_list')
    return render(request, 'src/transaction_confirm_delete.html', {'transaction': transaction})

# Purchase Order Views
@login_required(login_url='login')
def purchase_order_list(request):
    orders = PurchaseOrder.objects.all()
    return render(request, 'src/purchase_order_list.html', {'orders': orders})


@login_required(login_url='login')
def purchase_order_create(request):
    if request.method == 'POST':
        item_id = request.POST.get('item')
        quantity_ordered = request.POST.get('quantity_ordered')
        received_quantity = request.POST.get('received_quantity')
        price_per_unit = request.POST.get('price_per_unit')
        supplier_id = request.POST.get('supplier')
        received_date = request.POST.get('received_date')

        # Convert input strings to integers or floats
        quantity_ordered = int(quantity_ordered) if quantity_ordered else 0
        received_quantity = int(received_quantity) if received_quantity else 0
        price_per_unit = float(price_per_unit) if price_per_unit else 0.0

        item = get_object_or_404(Item, pk=item_id)
        supplier = get_object_or_404(Supplier, pk=supplier_id) if supplier_id else None

        # Create the PurchaseOrder instance
        order = PurchaseOrder.objects.create(
            item=item,
            quantity_ordered=quantity_ordered,
            received_quantity=received_quantity,
            price_per_unit=price_per_unit,
            supplier=supplier,
            received_date=received_date
        )

        # Update the item's quantity in stock
        item.quantity_in_stock += received_quantity
        item.save()

        return redirect('purchase_order_list')

    items = Item.objects.all()
    suppliers = Supplier.objects.all()
    return render(request, 'src/purchase_order_form.html', {'items': items, 'suppliers': suppliers})



@login_required(login_url='login')
def purchase_order_update(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    if request.method == 'POST':
        item_id = request.POST.get('item')
        quantity_ordered = request.POST.get('quantity_ordered')
        received_quantity = request.POST.get('received_quantity')
        price_per_unit = request.POST.get('price_per_unit')
        supplier_id = request.POST.get('supplier')
        received_date = request.POST.get('received_date')

        # Convert input strings to integers or floats
        quantity_ordered = int(quantity_ordered) if quantity_ordered else 0
        received_quantity = int(received_quantity) if received_quantity else 0
        price_per_unit = float(price_per_unit) if price_per_unit else 0.0

        item = get_object_or_404(Item, pk=item_id)
        supplier = get_object_or_404(Supplier, pk=supplier_id) if supplier_id else None

        # Update the PurchaseOrder instance
        order.item = item
        order.quantity_ordered = quantity_ordered
        order.received_quantity = received_quantity
        order.price_per_unit = price_per_unit
        order.supplier = supplier
        order.received_date = received_date
        order.save()

        # Update the item's quantity in stock based on the new received quantity
        item.quantity_in_stock += received_quantity
        item.save()

        return redirect('purchase_order_list')

    items = Item.objects.all()
    suppliers = Supplier.objects.all()
    return render(request, 'src/purchase_order_form.html', {'order': order, 'items': items, 'suppliers': suppliers})


@login_required(login_url='login')
def purchase_order_delete(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    if request.method == 'POST':
        order.delete()
        return redirect('purchase_order_list')
    return render(request, 'src/purchase_order_confirm_delete.html', {'order': order})





def _active_roster(queryset, include_inactive):
    """Students fetch active-only by default; callers opt in to include inactive ones."""
    return queryset if include_inactive else queryset.filter(status='active')


def _eyfs_classes_qs():
    """KG/Reception classes only - these use the EYFS skills checklist instead of the CA/Exam Result model."""
    return SchoolClass.objects.filter(section__name__in=['KINDERGARTEN', 'RECEPTION']).order_by('name', 'arm')


def _term_number(term):
    """Map a Term's name to the 1/2/3 used to tag EYFSSkill rows, regardless of
    whether this session names terms "First Term"/"Second Term"/"Third Term"
    or the legacy "1"/"2"/"3"."""
    name = (term.name or '').strip().lower()
    if name.startswith('first') or name == '1':
        return 1
    if name.startswith('second') or name == '2':
        return 2
    if name.startswith('third') or name == '3':
        return 3
    return None


def _eyfs_level_for_class(school_class):
    """KINDERGARTEN or RECEPTION, so each level can have its own EYFSSkillArea curriculum."""
    return (school_class.section.name or '').strip().upper()


def _eyfs_skills_for(term_number, school_class):
    level = _eyfs_level_for_class(school_class)
    return EYFSSkill.objects.filter(
        term_number=term_number, area__level__in=[level, 'BOTH']
    )


@login_required(login_url='login')
def result_entry(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        term_id = request.POST.get('term')
        session_id = request.POST.get('session')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if term_id and session_id and class_id and subject_id:
            term = get_object_or_404(Term, pk=term_id)
            session = get_object_or_404(Session, pk=session_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)
            students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

            if 'save_results' in request.POST:
                for student in students:
                    # Ensure that marks are integers, defaulting to 0 if invalid or missing
                    ca1_marks = request.POST.get(f'ca1_{student.id}', '0')
                    ca2_marks = request.POST.get(f'ca2_{student.id}', '0')
                    home_work_marks = request.POST.get(f'home_work_{student.id}', '0')
                    activity_marks = request.POST.get(f'activity_{student.id}', '0')
                    exam_marks = request.POST.get(f'exam_{student.id}', '0')

                    # Use int() conversion directly and handle exceptions
                    try:
                        ca1_marks = int(ca1_marks)
                    except ValueError:
                        ca1_marks = 0

                    try:
                        ca2_marks = int(ca2_marks)
                    except ValueError:
                        ca2_marks = 0

                    try:
                        home_work_marks = int(home_work_marks)
                    except ValueError:
                        home_work_marks = 0

                    try:
                        activity_marks = int(activity_marks)
                    except ValueError:
                        activity_marks = 0

                    try:
                        exam_marks = int(exam_marks)
                    except ValueError:
                        exam_marks = 0

                    # Check if result already exists
                    if Result.objects.filter(
                        student=student,
                        subject=subject,
                        class_assigned=school_class,
                        session=session,
                        term=term
                    ).exists():
                        messages.warning(request, f"Result for {student.first_name} {student.last_name} already exists.")
                    else:
                        # Create a new result if it doesn't exist
                        Result.objects.create(
                            student=student,
                            subject=subject,
                            class_assigned=school_class,
                            session=session,
                            term=term,
                            ca1_marks=ca1_marks,
                            ca2_marks=ca2_marks,
                            home_work_marks=home_work_marks,
                            activity_marks=activity_marks,
                            exam_marks=exam_marks,
                        )

                messages.success(request, "Results processed. Check warnings for existing records.")
                return redirect('result_entry')

            return render(request, 'src/result_entry.html', {
                'subjects': subjects,
                'classes': classes,
                'sessions': sessions,
                'terms': terms,
                'students': students,
                'selected_term': term,
                'selected_session': session,
                'selected_class': school_class,
                'selected_subject': subject,
                'include_inactive': include_inactive,
            })

    return render(request, 'src/result_entry.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


@login_required(login_url='login')
def result_update(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        term_id = request.POST.get('term')
        session_id = request.POST.get('session')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')

        include_inactive = request.POST.get('include_inactive') == 'on'

        if term_id and session_id and class_id and subject_id:
            term = get_object_or_404(Term, pk=term_id)
            session = get_object_or_404(Session, pk=session_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)
            students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

            # Load existing results for the selected session, term, class, and subject
            results = Result.objects.filter(
                session=session, term=term, class_assigned=school_class, subject=subject
            )
            if not include_inactive:
                results = results.filter(student__status='active')

            # If the save button is clicked, update the results
            if 'save_results' in request.POST:
                for result in results:
                    # Ensure that marks are integers, defaulting to 0 if invalid or missing
                    ca1_marks = request.POST.get(f'ca1_{result.student.id}', '0')
                    ca2_marks = request.POST.get(f'ca2_{result.student.id}', '0')
                    home_work_marks = request.POST.get(f'home_work_{result.student.id}', '0')
                    activity_marks = request.POST.get(f'activity_{result.student.id}', '0')
                    exam_marks = request.POST.get(f'exam_{result.student.id}', '0')

                    # Use int() conversion directly and handle exceptions
                    try:
                        result.ca1_marks = int(ca1_marks)
                    except ValueError:
                        result.ca1_marks = 0

                    try:
                        result.ca2_marks = int(ca2_marks)
                    except ValueError:
                        result.ca2_marks = 0

                    try:
                        result.home_work_marks = int(home_work_marks)
                    except ValueError:
                        result.home_work_marks = 0

                    try:
                        result.activity_marks = int(activity_marks)
                    except ValueError:
                        result.activity_marks = 0

                    try:
                        result.exam_marks = int(exam_marks)
                    except ValueError:
                        result.exam_marks = 0

                    result.save()

                messages.success(request, "Results successfully updated.")
                return redirect('result_update')

            return render(request, 'src/result_update.html', {
                'subjects': subjects,
                'classes': classes,
                'sessions': sessions,
                'terms': terms,
                'students': students,
                'results': results,
                'selected_term': term,
                'selected_session': session,
                'selected_class': school_class,
                'selected_subject': subject,
                'include_inactive': include_inactive,
            })

    return render(request, 'src/result_update.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })



@login_required(login_url='login')
def download_template(request):
    classes = SchoolClass.objects.all()

    if request.method == 'POST':
        class_id = request.POST.get('class_assigned')
        include_inactive = request.POST.get('include_inactive') == 'on'
        school_class = get_object_or_404(SchoolClass, pk=class_id)
        students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

        # Create an in-memory output file for the new workbook.
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        worksheet = workbook.add_worksheet()

        # Define the headers
        worksheet.write('A1', 'Student ID')
        worksheet.write('B1', 'Student Name')
        worksheet.write('C1', '1st CA Marks')
        worksheet.write('D1', '2nd CA Marks')
        worksheet.write('E1', 'Home Work Marks')
        worksheet.write('F1', 'Activity Marks')
        worksheet.write('G1', 'Exam Marks')
        worksheet.write('H1', 'Admission Number')

        # Write student data
        for row_num, student in enumerate(students, start=2):
            worksheet.write(f'A{row_num}', student.id)
            worksheet.write(f'B{row_num}', f"{student.first_name} {student.last_name}")
            worksheet.write(f'C{row_num}', 0)  # Placeholder for 1st CA Marks
            worksheet.write(f'D{row_num}', 0)  # Placeholder for 2nd CA Marks
            worksheet.write(f'E{row_num}', 0)  # Placeholder for Home Work Marks
            worksheet.write(f'F{row_num}', 0)  # Placeholder for Activity Marks
            worksheet.write(f'G{row_num}', 0)  # Placeholder for Exam Marks
            worksheet.write(f'H{row_num}', student.admission_number)  # Placeholder for Exam Marks

        workbook.close()
        output.seek(0)

        # Return the Excel file as a response
        response = HttpResponse(
            output,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename=template_{school_class.name}_{school_class.arm}.xlsx'

        return response

    return render(request, 'src/download_template.html', {'classes': classes})



@login_required(login_url='login')
def upload_results(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        excel_file = request.FILES.get('excel_file')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if session_id and term_id and class_id and subject_id and excel_file:
            session = get_object_or_404(Session, pk=session_id)
            term = get_object_or_404(Term, pk=term_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)

            workbook = openpyxl.load_workbook(excel_file)
            worksheet = workbook.active

            for row in worksheet.iter_rows(min_row=2, values_only=True):
                student_id, ca1_marks, ca2_marks, home_work_marks, activity_marks, exam_marks = row[0], row[2], row[3], row[4], row[5], row[6]

                try:
                    student = Student.objects.get(id=student_id, enrolled_class=school_class)

                    if not include_inactive and student.status != 'active':
                        messages.warning(request, f"Skipped {student.first_name} {student.last_name} — inactive. Check 'Include inactive students' to update inactive students too.")
                        continue

                    # Check if result already exists
                    if not Result.objects.filter(
                        student=student,
                        subject=subject,
                        class_assigned=school_class,
                        session=session,
                        term=term
                    ).exists():
                        # Create a new result
                        Result.objects.create(
                            student=student,
                            subject=subject,
                            class_assigned=school_class,
                            session=session,
                            term=term,
                            ca1_marks=int(ca1_marks),
                            ca2_marks=int(ca2_marks),
                            home_work_marks=int(home_work_marks),
                            activity_marks=int(activity_marks),
                            exam_marks=int(exam_marks),
                        )
                    else:
                        messages.warning(request, f"Result for {student.first_name} {student.last_name} already exists.")
                except Student.DoesNotExist:
                    messages.error(request, f"Student with ID {student_id} not found.")

            messages.success(request, "Results successfully uploaded.")
            return redirect('upload_results')

    return render(request, 'src/upload_results.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.comments import Comment  # Add this import
import openpyxl

@login_required(login_url='login')
def download_result_template(request):
    """Download Excel template for uploading results based on selected class"""
    
    if request.method == 'POST':
        class_id = request.POST.get('class_assigned')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if not class_id:
            messages.error(request, "Please select a class first.")
            return redirect('upload_results')

        school_class = get_object_or_404(SchoolClass, pk=class_id)

        # Get all students in the selected class
        students = _active_roster(
            Student.objects.filter(enrolled_class=school_class).order_by('first_name', 'last_name'),
            include_inactive,
        )
        
        if not students.exists():
            messages.warning(request, f"No students found in {school_class.name}. Please add students first.")
            return redirect('upload_results')
        
        # Create workbook and worksheet
        wb = Workbook()
        ws = wb.active
        ws.title = f"{school_class.name}_Results_Template"
        
        # Define styles
        header_font = Font(bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        # Define headers
        headers = [
            ("Student ID", "Student ID (Required) - Do not modify"),
            ("First Name", "Student First Name - Auto-filled, do not modify"),
            ("Last Name", "Student Last Name - Auto-filled, do not modify"),
            ("CA 1 Marks", "CA 1 (0-20) - Enter marks here"),
            ("CA 2 Marks", "CA 2 (0-20) - Enter marks here"),
            ("Homework Marks", "Homework (0-10) - Enter marks here"),
            ("Activity Marks", "Activity (0-10) - Enter marks here"),
            ("Exam Marks", "Exam (0-40) - Enter marks here")
        ]
        
        # Write headers
        for col_idx, (header, tooltip) in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border
            
            # Add comment/tooltip - FIXED: Create Comment object properly
            comment = Comment(tooltip, "System")
            cell.comment = comment
        
        # Write student data
        for row_idx, student in enumerate(students, start=2):
            # Student ID (Column A)
            cell_id = ws.cell(row=row_idx, column=1, value=student.id)
            cell_id.border = thin_border
            cell_id.alignment = Alignment(horizontal="center")
            
            # First Name (Column B)
            cell_first = ws.cell(row=row_idx, column=2, value=student.first_name)
            cell_first.border = thin_border
            
            # Last Name (Column C)
            cell_last = ws.cell(row=row_idx, column=3, value=student.last_name)
            cell_last.border = thin_border
            
            # Marks columns (D-H) - leave empty for user to fill
            for col_idx in range(4, 9):  # Columns D through H
                cell = ws.cell(row=row_idx, column=col_idx, value="")
                cell.border = thin_border
                cell.alignment = Alignment(horizontal="center")
        
        # Set column widths
        column_widths = {
            'A': 15,  # Student ID
            'B': 20,  # First Name
            'C': 20,  # Last Name
            'D': 12,  # CA 1
            'E': 12,  # CA 2
            'F': 15,  # Homework
            'G': 15,  # Activity
            'H': 12,  # Exam
        }
        
        for col, width in column_widths.items():
            ws.column_dimensions[col].width = width
        
        # Freeze header row
        ws.freeze_panes = 'A2'
        
        # Add validation notes in a separate sheet
        instructions_sheet = wb.create_sheet("Instructions")
        
        instructions = [
            ["INSTRUCTIONS FOR UPLOADING RESULTS"],
            [""],
            ["1. DO NOT modify the Student ID, First Name, or Last Name columns"],
            ["2. Enter marks only in the columns D through H (CA1, CA2, Homework, Activity, Exam)"],
            ["3. Marks ranges:"],
            ["   - CA 1: 0 - 20"],
            ["   - CA 2: 0 - 20"],
            ["   - Homework: 0 - 10"],
            ["   - Activity: 0 - 10"],
            ["   - Exam: 0 - 40"],
            ["4. Leave empty if student has no marks"],
            ["5. Do not change the file structure or delete any rows"],
            ["6. Save the file before uploading"],
            ["7. Make sure all marks are numbers"],
            [""],
            ["Class:", school_class.name],
            ["Number of Students:", len(students)],
        ]
        
        for row_idx, row_data in enumerate(instructions, start=1):
            for col_idx, value in enumerate(row_data, start=1):
                cell = instructions_sheet.cell(row=row_idx, column=col_idx, value=value)
                if row_idx == 1:
                    cell.font = Font(bold=True, size=14)
        
        instructions_sheet.column_dimensions['A'].width = 50
        instructions_sheet.column_dimensions['B'].width = 20
        
        # Create HTTP response
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{school_class.name}_results_template.xlsx"'
        
        wb.save(response)
        return response
    
    # If GET request, redirect to upload page
    messages.error(request, "Please select a class from the upload page first.")
    return redirect('upload_results')

@login_required(login_url='login')
def upload_missed_results(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        excel_file = request.FILES.get('excel_file')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if session_id and term_id and class_id and subject_id and excel_file:
            session = get_object_or_404(Session, pk=session_id)
            term = get_object_or_404(Term, pk=term_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)

            workbook = openpyxl.load_workbook(excel_file)
            worksheet = workbook.active

            for row in worksheet.iter_rows(min_row=2, values_only=True):
                student_id, ca1_marks, ca2_marks, home_work_marks, activity_marks, exam_marks = row[0], row[2], row[3], row[4], row[5], row[6]

                try:
                    student = Student.objects.get(id=student_id, enrolled_class=school_class)

                    if not include_inactive and student.status != 'active':
                        messages.warning(request, f"Skipped {student.first_name} {student.last_name} — inactive. Check 'Include inactive students' to update inactive students too.")
                        continue

                    # Check if result does not already exist (i.e., missed student)
                    if not Result.objects.filter(
                        student=student,
                        subject=subject,
                        class_assigned=school_class,
                        session=session,
                        term=term
                    ).exists():
                        # Create a new result for the missed student
                        Result.objects.create(
                            student=student,
                            subject=subject,
                            class_assigned=school_class,
                            session=session,
                            term=term,
                            ca1_marks=int(ca1_marks),
                            ca2_marks=int(ca2_marks),
                            home_work_marks=int(home_work_marks),
                            activity_marks=int(activity_marks),
                            exam_marks=int(exam_marks),
                        )
                        messages.success(request, f"Result for {student.first_name} {student.last_name} added successfully.")
                    else:
                        messages.warning(request, f"Result for {student.first_name} {student.last_name} already exists.")

                except Student.DoesNotExist:
                    messages.error(request, f"Student with ID {student_id} not found in the selected class.")

            return redirect('upload_missed_results')

    return render(request, 'src/upload_missed_results.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


@login_required(login_url='login')
def download_behavioral_template(request):
    classes = SchoolClass.objects.all()

    if request.method == 'POST':
        class_id = request.POST.get('class_assigned')
        include_inactive = request.POST.get('include_inactive') == 'on'
        school_class = get_object_or_404(SchoolClass, pk=class_id)
        students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

        # Create an in-memory output file for the new workbook.
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        worksheet = workbook.add_worksheet()

        # Define the headers
        worksheet.write('A1', 'Student ID')
        worksheet.write('B1', 'Student Name')
        worksheet.write('C1', 'Conduct')
        worksheet.write('D1', 'Punctuality')
        worksheet.write('E1', 'Dedication')
        worksheet.write('F1', 'Participation')
        worksheet.write('G1', 'Hospitality')
        worksheet.write('H1', 'Neatness')
        worksheet.write('I1', 'Creativity')
        worksheet.write('J1', 'Physical')

        # Write student data
        for row_num, student in enumerate(students, start=2):
            worksheet.write(f'A{row_num}', student.id)
            worksheet.write(f'B{row_num}', f"{student.first_name} {student.last_name}")
            worksheet.write(f'C{row_num}', '')  # Placeholder for Conduct
            worksheet.write(f'D{row_num}', '')  # Placeholder for Punctuality
            worksheet.write(f'E{row_num}', '')  # Placeholder for Dedication
            worksheet.write(f'F{row_num}', '')  # Placeholder for Participation
            worksheet.write(f'G{row_num}', '')  # Placeholder for Hospitality
            worksheet.write(f'H{row_num}', '')  # Placeholder for Neatness
            worksheet.write(f'I{row_num}', '')  # Placeholder for Creativity
            worksheet.write(f'J{row_num}', '')  # Placeholder for Physical

        workbook.close()
        output.seek(0)

        # Return the Excel file as a response
        response = HttpResponse(
            output,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename=behavioral_template_{school_class.name}.xlsx'

        return response

    return render(request, 'src/download_behavioral_template.html', {'classes': classes})




@login_required(login_url='login')
def upload_behavioral_assessments(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        excel_file = request.FILES.get('excel_file')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if session_id and term_id and class_id and excel_file:
            session = get_object_or_404(Session, pk=session_id)
            term = get_object_or_404(Term, pk=term_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)

            workbook = openpyxl.load_workbook(excel_file)
            worksheet = workbook.active

            for row in worksheet.iter_rows(min_row=2, values_only=True):
                # Ensure you are reading the correct columns
                student_id = row[0]
                conduct = row[2]
                punctuality = row[3]
                dedication = row[4]
                participation = row[5]
                hospitality = row[6]
                neatness = row[7]
                creativity = row[8]
                physical = row[9]

                try:
                    student = Student.objects.get(id=student_id, enrolled_class=school_class)

                    if not include_inactive and student.status != 'active':
                        messages.warning(request, f"Skipped {student.first_name} {student.last_name} — inactive. Check 'Include inactive students' to update inactive students too.")
                        continue

                    # Check if behavioral assessment already exists
                    behavioral_assessment, created = StudentBehaviouralAssessment.objects.update_or_create(
                        student=student,
                        session=session,
                        term=term,
                        school_class=school_class,
                        defaults={
                            'conduct': int(conduct) if conduct and str(conduct).isdigit() else 0,
                            'punctuality': int(punctuality) if punctuality and str(punctuality).isdigit() else 0,
                            'dedication': int(dedication) if dedication and str(dedication).isdigit() else 0,
                            'participation': int(participation) if participation and str(participation).isdigit() else 0,
                            'hospitality': int(hospitality) if hospitality and str(hospitality).isdigit() else 0,
                            'neatness': int(neatness) if neatness and str(neatness).isdigit() else 0,
                            'creativity': int(creativity) if creativity and str(creativity).isdigit() else 0,
                            'physical': int(physical) if physical and str(physical).isdigit() else 0,
                        }
                    )

                    if created:
                        messages.success(request, f"Assessment for {student.first_name} {student.last_name} added successfully.")
                    else:
                        messages.info(request, f"Assessment for {student.first_name} {student.last_name} updated successfully.")

                except Student.DoesNotExist:
                    messages.error(request, f"Student with ID {student_id} not found in the selected class.")
                except ValueError as e:
                    messages.error(request, f"Error processing row for student ID {student_id}: {e}")

            return redirect('upload_behavioral_assessments')

    return render(request, 'src/upload_behavioral_assessments.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })




@login_required(login_url='login')
def view_behavioral_assessments(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()
    assessments = None

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')

        if session_id and term_id and class_id:
            session = get_object_or_404(Session, pk=session_id)
            term = get_object_or_404(Term, pk=term_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)

            # Query for behavioral assessments based on selected filters
            assessments = StudentBehaviouralAssessment.objects.filter(
                session=session,
                term=term,
                school_class=school_class
            )

            if not assessments.exists():
                messages.warning(request, "No behavioral assessments found for the selected criteria.")

    return render(request, 'src/view_behavioral_assessments.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
        'assessments': assessments,
    })







@login_required(login_url='login')
def select_class_for_result(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')

        if session_id and term_id and class_id:
            url = reverse('display_class_results', args=[session_id, term_id, class_id])
            if request.POST.get('include_inactive') == 'on':
                url += '?include_inactive=1'
            return redirect(url)

    return render(request, 'src/select_class_for_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })



from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.template.loader import render_to_string

from .models import *
from weasyprint import HTML
import zipfile
from io import BytesIO

import base64

def image_to_base64(image_field):
    if image_field and image_field.path:
        try:
            with open(image_field.path, "rb") as img:
                return base64.b64encode(img.read()).decode('utf-8')
        except:
            return None
    return None



@login_required(login_url='login')
def display_class_results(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)

    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    total_students = students.count()

    school_config = SchoolConfig.objects.last()

    results_data = []

    for student in students:
        results = Result.objects.filter(
            session=session,
            term=term,
            class_assigned=school_class,
            student=student
        ).select_related('subject')

        total_score = sum(r.total_marks for r in results)
        num_subjects = results.count()
        average_score = total_score / num_subjects if num_subjects > 0 else 0

        # Grading
        if 76 <= average_score <= 100:
            overall_grade = "A+"
        elif 70 <= average_score < 76:
            overall_grade = "A"
        elif 65 <= average_score < 70:
            overall_grade = "A-"
        elif 60 <= average_score < 65:
            overall_grade = "B+"
        elif 55 <= average_score < 60:
            overall_grade = "B"
        elif 50 <= average_score < 55:
            overall_grade = "B-"
        elif 46 <= average_score < 50:
            overall_grade = "C+"
        elif 43 <= average_score < 46:
            overall_grade = "C"
        elif 39 <= average_score < 43:
            overall_grade = "C-"
        else:
            overall_grade = "F"

        # Behavioral
        behavioral_assessment = StudentBehaviouralAssessment.objects.filter(
            session=session,
            term=term,
            school_class=school_class,
            student=student
        ).first()

        # Comments
        if average_score >= 65:
            eng = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            ar_m = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            ar_f = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif average_score >= 50:
            eng = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            ar_m = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            ar_f = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif average_score >= 39:
            eng = "A GOOD RESULT, TRY HARDER NEXT TERM."
            ar_m = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            ar_f = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        else:
            eng = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
            ar_m = "تقدير ضعيف،يرجى منه التقدم"
            ar_f = "تقدير ضعيف، يرجى منها التقدم"

        if student.gender == "Male":
            comments = f"{eng}\n{ar_m}"
        else:
            comments = f"{eng}\n{ar_f}"

        results_data.append({
            'student': student,
            'results': results,
            'total_score': total_score,
            'average_score': average_score,
            'overall_grade': overall_grade,
            'behavioral_assessment': behavioral_assessment,
            'comments': comments,
        })
    header_image_url = None
    signature_image_url = None

    header_image_base64 = image_to_base64(school_config.header_image)
    signature_image_base64 = image_to_base64(school_config.signature_image)

    if school_config and school_config.header_image:
        header_image_url = request.build_absolute_uri(school_config.header_image.url)

    if school_config and school_config.signature_image:
        signature_image_url = request.build_absolute_uri(school_config.signature_image.url)

    return render(request, 'src/display_class_results.html', {
        'session': session,
        'term': term,
        'school_class': school_class,
        'results_data': results_data,
        'school_config': school_config,
        
        'total_students': total_students,
        'header_image_url': header_image_url,
        'signature_image_url': signature_image_url,
        'header_image_base64': header_image_base64,
        'signature_image_base64': signature_image_base64,
        'include_inactive': include_inactive,
    })





@login_required(login_url='login')
def download_all_results_pdf(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)

    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    school_config = SchoolConfig.objects.last()

    zip_buffer = BytesIO()

    with zipfile.ZipFile(zip_buffer, 'w') as zip_file:
        for student in students:

            results = Result.objects.filter(
                session=session,
                term=term,
                class_assigned=school_class,
                student=student
            ).select_related('subject')

            total_score = sum(r.total_marks for r in results)
            num_subjects = results.count()
            average_score = total_score / num_subjects if num_subjects > 0 else 0

            # ============================
            # GRADE LOGIC
            # ============================
            if 76 <= average_score <= 100:
                overall_grade = "A+"
            elif 70 <= average_score < 76:
                overall_grade = "A"
            elif 65 <= average_score < 70:
                overall_grade = "A-"
            elif 60 <= average_score < 65:
                overall_grade = "B+"
            elif 55 <= average_score < 60:
                overall_grade = "B"
            elif 50 <= average_score < 55:
                overall_grade = "B-"
            elif 46 <= average_score < 50:
                overall_grade = "C+"
            elif 43 <= average_score < 46:
                overall_grade = "C"
            elif 39 <= average_score < 43:
                overall_grade = "C-"
            else:
                overall_grade = "F"


            # ============================
            # COMMENTS LOGIC
            # ============================
            if average_score >= 65:
                eng = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
                ar_m = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
                ar_f = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
            elif average_score >= 50:
                eng = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
                ar_m = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
                ar_f = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
            elif average_score >= 39:
                eng = "A GOOD RESULT, TRY HARDER NEXT TERM."
                ar_m = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
                ar_f = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
            else:
                eng = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
                ar_m = "تقدير ضعيف،يرجى منه التقدم"
                ar_f = "تقدير ضعيف، يرجى منها التقدم"

            if student.gender == "Male":
                comments = f"{eng}\n{ar_m}"
            else:
                comments = f"{eng}\n{ar_f}"

            # ============================
            # IMAGE FIX (IMPORTANT)
            # ============================
            header_image_url = None
            signature_image_url = None

            if school_config and school_config.header_image:
                header_image_url = f"file://{school_config.header_image.path}"

            if school_config and school_config.signature_image:
                signature_image_url = f"file://{school_config.signature_image.path}"

            # ============================
            # RENDER TEMPLATE
            # ============================
            html_string = render_to_string(
                'src/display_class_results.html',
                {
                    'results_data': [{
                        'student': student,
                        'results': results,
                        'total_score': total_score,
                        'average_score': average_score,
                       
                        'behavioral_assessment': None,
                        'comments': '',
                        'overall_grade': overall_grade,
                        'comments': comments,
                    }],
                    'school_config': school_config,
                    'session': session,
                    'term': term,
                    'school_class': school_class,
                    'total_students': students.count(),
                    'header_image_url': header_image_url,
                    'signature_image_url': signature_image_url,
                },
                request=request
            )

            # ============================
            # GENERATE PDF (IMPORTANT FIX)
            # ============================
            pdf = HTML(
                string=html_string,
                base_url=request.build_absolute_uri('/')
            ).write_pdf()

            # ============================
            # SAVE TO ZIP
            # ============================
            filename = f"{student.first_name}_{student.last_name}_{student.admission_number}.pdf"
            zip_file.writestr(filename, pdf)

    zip_buffer.seek(0)

    response = HttpResponse(zip_buffer, content_type='application/zip')
    response['Content-Disposition'] = 'attachment; filename="all_results.zip"'
    return response



@login_required(login_url='login')
def download_single_result_pdf(request, student_id, session_id, term_id, class_id):
    student = get_object_or_404(Student, pk=student_id)
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)

    school_config = SchoolConfig.objects.last()

    results = Result.objects.filter(
        session=session,
        term=term,
        class_assigned=school_class,
        student=student
    ).select_related('subject')

    total_score = sum(r.total_marks for r in results)
    num_subjects = results.count()
    average_score = total_score / num_subjects if num_subjects > 0 else 0

    # ============================
    # GRADE LOGIC
    # ============================
    if 76 <= average_score <= 100:
        overall_grade = "A+"
    elif 70 <= average_score < 76:
        overall_grade = "A"
    elif 65 <= average_score < 70:
        overall_grade = "A-"
    elif 60 <= average_score < 65:
        overall_grade = "B+"
    elif 55 <= average_score < 60:
        overall_grade = "B"
    elif 50 <= average_score < 55:
        overall_grade = "B-"
    elif 46 <= average_score < 50:
        overall_grade = "C+"
    elif 43 <= average_score < 46:
        overall_grade = "C"
    elif 39 <= average_score < 43:
        overall_grade = "C-"
    else:
        overall_grade = "F"


    # ============================
    # COMMENTS LOGIC
    # ============================
    if average_score >= 65:
        eng = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
        ar_m = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
        ar_f = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
    elif average_score >= 50:
        eng = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
        ar_m = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
        ar_f = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
    elif average_score >= 39:
        eng = "A GOOD RESULT, TRY HARDER NEXT TERM."
        ar_m = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
        ar_f = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
    else:
        eng = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
        ar_m = "تقدير ضعيف،يرجى منه التقدم"
        ar_f = "تقدير ضعيف، يرجى منها التقدم"

    if student.gender == "Male":
        comments = f"{eng}\n{ar_m}"
    else:
        comments = f"{eng}\n{ar_f}"

    # ============================
    # IMAGE FIX (IMPORTANT)
    # ============================
    header_image_url = None
    signature_image_url = None

    if school_config and school_config.header_image:
        header_image_url = f"file://{school_config.header_image.path}"

    if school_config and school_config.signature_image:
        signature_image_url = f"file://{school_config.signature_image.path}"

    # ============================
    # RENDER TEMPLATE
    # ============================
    html_string = render_to_string(
        'src/display_class_results.html',
        {
            'results_data': [{
                'student': student,
                'results': results,
                'total_score': total_score,
                'average_score': average_score,
           
                'behavioral_assessment': None,
             
                'overall_grade': overall_grade,
                'comments': comments,
            }],
            'school_config': school_config,
            'session': session,
            'term': term,
            'school_class': school_class,
            'total_students': Student.objects.filter(enrolled_class=school_class).count(),
            'header_image_url': header_image_url,
            'signature_image_url': signature_image_url,
        }
    )

    # ============================
    # GENERATE PDF (IMPORTANT FIX)
    # ============================
    pdf = HTML(
        string=html_string,
        base_url=request.build_absolute_uri('/')
    ).write_pdf()

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{student.first_name}_{student.last_name}.pdf"'

    return response

@login_required(login_url='login')
def student_result_search(request):
    sessions = Session.objects.all()
    terms = Term.objects.all()
    classes = SchoolClass.objects.all()
    school_config = SchoolConfig.objects.last()  # Retrieve the latest school config

    if request.method == 'GET':
        return render(request, 'src/student_result_search.html', {
            'sessions': sessions,
            'terms': terms,
            'classes': classes,
            'school_config': school_config,  # Pass the school config to the template
        })



@login_required(login_url='login')
def view_student_result(request):
    # Get data from form (session, term, class, and admission number)
    session_id = request.GET.get('session_id')
    term_id = request.GET.get('term_id')
    class_id = request.GET.get('class_id')
    admission_number = request.GET.get('admission_number')

    # Fetch session, term, class, and student
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    student = get_object_or_404(Student, admission_number=admission_number)

    # Fetch results for the student in the selected session, term, and class
    results = Result.objects.filter(
        session=session,
        term=term,
        class_assigned=school_class,
        student=student
    )

    # Calculate total score and average
    total_score = sum(result.ca1_marks + result.ca2_marks + result.home_work_marks + result.activity_marks + result.exam_marks for result in results)
    num_subjects = results.count()
    average_score = total_score / num_subjects if num_subjects > 0 else 0
    

    # Calculate subject position for each result
    student_results = []
    for result in results:
        # Get all results for the same subject, class, term, and session
        subject_results = Result.objects.filter(
            subject=result.subject,
            session=session,
            term=term,
            class_assigned=school_class
        )

        # Sort results by total marks (CA1 + CA2 + Exam)
        subject_results = sorted(subject_results, key=lambda r: r.ca1_marks + r.ca2_marks + r.home_work_marks + r.activity_marks + r.exam_marks, reverse=True)

        # Find the position of the current student
        position = subject_results.index(result) + 1
        position_with_ordinal = ordinal(position)  # Convert to ordinal

        # Append each subject's result and position to the student's result data
        student_results.append({
            'subject': result.subject,
            'ca1_marks': result.ca1_marks,
            'ca2_marks': result.ca2_marks,
            'home_work_marks': result.home_work_marks,
            'activity_marks': result.activity_marks,
            'exam_marks': result.exam_marks,
            'total_marks': result.ca1_marks + result.ca2_marks + result.exam_marks,
            'grade': result.grade,
            'position': position_with_ordinal  # Ordinal position
        })

    # Fetch behavioral assessment
    behavioral_assessment = StudentBehaviouralAssessment.objects.filter(
        session=session,
        term=term,
        school_class=school_class,
        student=student
    ).first()

    # Retrieve the fee structure for the student's class, session, and term
    fee_structure = FeeStructure.objects.filter(
        class_assigned=school_class,
        session=session,
        term=term
    ).first()

    # Total fee from the structure (if exists)
    total_fee = fee_structure.amount if fee_structure else 0

    # Retrieve payment made by the student for the same session and term
    payment = Payment.objects.filter(
        student=student,
        session=session,
        term=term
    ).aggregate(amount_paid=Sum('amount_paid'))['amount_paid'] or 0

    # Calculate outstanding balance
    outstanding_balance = total_fee - payment

    # Comments based on average score
    if 76 <= average_score <= 100:
        comments = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
    elif 70 <= average_score <= 75:
        comments = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
    elif 65 <= average_score <= 69:
        comments = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
    elif 60 <= average_score <= 64:
        comments = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
    elif 55 <= average_score <= 59:
        comments = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
    elif 50 <= average_score <= 54:
        comments = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
    elif 46 <= average_score <= 49:
        comments = "A GOOD RESULT, TRY HARDER NEXT TERM."
    elif 43 <= average_score <= 45:
        comments = "A GOOD RESULT, TRY HARDER NEXT TERM."
    elif 39 <= average_score <= 42:
        comments = "A GOOD RESULT, TRY HARDER NEXT TERM."
    elif 0 <= average_score <= 38:
        comments = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
    else:
        comments = "Invalid score."

    # Prepare data for the template
    school_config = SchoolConfig.objects.last()

    context = {
        'student': student,
        'results': student_results,  # Using updated results with positions
        'total_score': total_score,
        'average_score': average_score,
        'behavioral_assessment': behavioral_assessment,
        'total_fee': total_fee,
        'amount_paid': payment,
        'outstanding_balance': outstanding_balance,
        'school_config': school_config,  # For header and signature images
        'comments': comments,
    }

    return render(request, 'src/view_student_result.html', context)


def result_checker(request):

    if request.method == 'POST':
        # Get form data
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        admission_number = request.POST.get('admission_number')
        token_code = request.POST.get('token')

        student = Student.objects.get(admission_number=admission_number)

        session = Session.objects.get(id=session_id)
        term = Term.objects.get(id=term_id)
        try:
            token = Token.objects.get(token_code=token_code)
            token.use_token(student, session, term)
            print("Token successfully used!")
            return redirect('display_single_result', session_id=session_id, term_id=term_id, student_id=student.id, token_code=token_code)

        except Token.DoesNotExist:
        # Handle case where the token is invalid
            return render(request, 'src/error.html', {
                'message': 'Invalid token or usage count exceeded.',
                
            })
        except ValueError as e:
                    # Handle case where the token is invalid
            return render(request, 'src/error.html', {
                'message': f"Error: {str(e)}",

            })

    context = {
        'sessions': Session.objects.all(),
        'terms': Term.objects.all(),
    }

    return render(request, 'src/result_checker.html', context)



def display_single_result(request, session_id, term_id, student_id, token_code):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    student = get_object_or_404(Student, id=student_id)
    school_class = get_object_or_404(SchoolClass, id=student.enrolled_class_id)
    token = get_object_or_404(Token, token_code=token_code)
    school_config = SchoolConfig.objects.last()

    results_data = []
      
    if token.session == session and token.term == term and token.associated_student == student and token.usage_count < token.max_usage:
        # Get all results for the student
        results = Result.objects.filter(session=session, term=term, student=student, class_assigned=school_class)

        # Compute total score and average for the student
        total_score = sum(
            result.ca1_marks + result.ca2_marks + result.home_work_marks +
            result.activity_marks + result.exam_marks for result in results
        )
        num_subjects = results.count()
        average_score = total_score / num_subjects if num_subjects > 0 else 0
        

        # Determine the overall grade
        if 76 <= average_score <= 100:
            overall_grade = "A+"
        elif 70 <= average_score < 76:  # Use `< 76` to include fractional values
            overall_grade = "A"
        elif 65 <= average_score < 70:  # Use `< 70` and so on
            overall_grade = "A-"
        elif 60 <= average_score < 65:
            overall_grade = "B+"
        elif 55 <= average_score < 60:
            overall_grade = "B"
        elif 50 <= average_score < 55:
            overall_grade = "B-"
        elif 46 <= average_score < 50:
            overall_grade = "C+"
        elif 43 <= average_score < 46:
            overall_grade = "C"
        elif 39 <= average_score < 43:
            overall_grade = "C-"
        elif 0 <= average_score < 39:
            overall_grade = "F"
        else:
            overall_grade = "Invalid score"


        # Fetch behavioral assessment
        behavioral_assessment = StudentBehaviouralAssessment.objects.filter(
            session=session, term=term, school_class=school_class, student=student
        ).first()

        # Retrieve fee structure for the student's class, session, and term
        fee_structure = FeeStructure.objects.filter(
            class_assigned=school_class, session=session, term=term
        ).first()

        total_fee = fee_structure.amount if fee_structure else 0

        # Retrieve payment made by the student for the same session and term
        payment = Payment.objects.filter(
            student=student, session=session, term=term
        ).aggregate(amount_paid=Sum('amount_paid'))['amount_paid'] or 0

        # Calculate outstanding balance
        outstanding_balance = total_fee - payment

        # Comments based on average score
        if 76 <= average_score <= 100:
            english_comment = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            arabic_comment_male = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            arabic_comment_female = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif 70 <= average_score <= 76:
            english_comment = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            arabic_comment_male = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            arabic_comment_female = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif 65 <= average_score <= 70:
            english_comment = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            arabic_comment_male = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            arabic_comment_female = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif 60 <= average_score <= 65:
            english_comment = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            arabic_comment_male = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif 55 <= average_score <= 60:
            english_comment = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            arabic_comment_male = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif 50 <= average_score <= 55:
            english_comment = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            arabic_comment_male = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif 46 <= average_score <= 50:
            english_comment = "A GOOD RESULT, TRY HARDER NEXT TERM."
            arabic_comment_male = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        elif 43 <= average_score <= 46:
            english_comment = "A GOOD RESULT, TRY HARDER NEXT TERM."
            arabic_comment_male = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        elif 39 <= average_score <= 43:
            english_comment = "A GOOD RESULT, TRY HARDER NEXT TERM."
            arabic_comment_male = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        elif 0 <= average_score <= 39:
            english_comment = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
            arabic_comment_male = "تقدير ضعيف،يرجى منه التقدم"
            arabic_comment_female = "تقدير ضعيف، يرجى منها التقدم"
        else:
            english_comment = "Invalid score."
            arabic_comment_male = arabic_comment_female = "درجة غير صالحة."

        # Determine gender-specific Arabic comment
        if student.gender == "Male":
            comments = f"{english_comment}\n{arabic_comment_male}"
        elif student.gender == "Female":
            comments = f"{english_comment}\n{arabic_comment_female}"
        else:
            comments = f"{english_comment}\nUnknown gender for Arabic comment."

        # Prepare results for the student and calculate positions for each subject
        student_results = []
        for result in results:
            # Fetch all results for the same subject, term, session, and class to calculate position
            subject_results = Result.objects.filter(
                subject=result.subject,
                session=session,
                term=term,
                class_assigned=school_class
            )

       
            # Convert position to ordinal representation
            position_ordinal = result.subject_position

            # Append each subject's result and position to the student's result data
            student_results.append({
                'subject': result.subject,
                'ca1_marks': result.ca1_marks,
                'ca2_marks': result.ca2_marks,
                'home_work_marks': result.home_work_marks,
                'activity_marks': result.activity_marks,
                'exam_marks': result.exam_marks,
                'total_marks': result.ca1_marks + result.ca2_marks + result.home_work_marks + result.activity_marks + result.exam_marks,
                'grade': result.grade,
                'position': position_ordinal  # Use the ordinal position
            })

        results_data.append({
            'student': student,
            'results': student_results,
            'total_score': total_score,
            'average_score': average_score,
            'overall_grade': overall_grade,
            'behavioral_assessment': behavioral_assessment,
            'comments': comments,
            'total_fee': total_fee,
            'amount_paid': payment,
            'outstanding_balance': outstanding_balance
        })

        return render(request, 'src/display_single_result.html', {
            'session': session,
            'term': term,
            'school_class': school_class,
            'results_data': results_data,
            'school_config': school_config,
        })

    else:
        # Handle case where the token is invalid
        return render(request, 'src/error.html', {
            'message': 'Invalid token or usage count exceeded.',
            'school_config': school_config,
        })




@login_required(login_url='login')
def select_class_for_result_summary(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')

        if session_id and term_id and class_id:
            url = reverse('display_class_results_summary', args=[session_id, term_id, class_id])
            if request.POST.get('include_inactive') == 'on':
                url += '?include_inactive=1'
            return redirect(url)

    return render(request, 'src/select_class_for_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })



@login_required(login_url='login')
def display_class_results_summary(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    school_config = SchoolConfig.objects.last()

    results_data = []

    for student in students:
        # Get all results for the student
        results = Result.objects.filter(
            session=session,
            term=term,
            class_assigned=school_class,
            student=student
        )

        # Compute total score and average for the student
        total_score = sum(result.ca1_marks + result.ca2_marks + result.home_work_marks + result.activity_marks + result.exam_marks for result in results)
        num_subjects = results.count()
        average_score = total_score / num_subjects if num_subjects > 0 else 0
        
        if 76 <= average_score <= 100:
            overall_grade = "A+"
        elif 70 <= average_score < 76:  # Use `< 76` to include fractional values
            overall_grade = "A"
        elif 65 <= average_score < 70:  # Use `< 70` and so on
            overall_grade = "A-"
        elif 60 <= average_score < 65:
            overall_grade = "B+"
        elif 55 <= average_score < 60:
            overall_grade = "B"
        elif 50 <= average_score < 55:
            overall_grade = "B-"
        elif 46 <= average_score < 50:
            overall_grade = "C+"
        elif 43 <= average_score < 46:
            overall_grade = "C"
        elif 39 <= average_score < 43:
            overall_grade = "C-"
        elif 0 <= average_score < 39:
            overall_grade = "F"
        else:
            overall_grade = "Invalid score"


       
        # Prepare results for the student and calculate positions for each subject
        student_results = []
        for result in results:
            # Fetch all results for the same subject, term, session, and class to calculate position
            subject_results = Result.objects.filter(
                subject=result.subject,
                session=session,
                term=term,
                class_assigned=school_class
            )

            # Calculate the total marks for each student and sort them
            subject_results = sorted(subject_results, key=lambda r: r.ca1_marks + r.ca2_marks + r.exam_marks, reverse=True)



            # Append each subject's result and position to the student's result data
            student_results.append({
                'subject': result.subject,
                'ca1_marks': result.ca1_marks,
                'ca2_marks': result.ca2_marks,
                'home_work_marks': result.home_work_marks,
                'activity_marks': result.activity_marks,
                'exam_marks': result.exam_marks,
                'total_marks': result.ca1_marks + result.ca2_marks + result.home_work_marks + result.activity_marks + result.exam_marks,
                'grade': result.grade,
   
            })

        results_data.append({
            'student': student,
            'results': student_results,
            'total_score': total_score,
            'average_score': average_score,
            'overall_grade': overall_grade,
        })

    return render(request, 'src/display_class_results_summary.html', {
        'session': session,
        'term': term,
        'school_class': school_class,
        'results_data': results_data,
        'school_config': school_config,
    })



@login_required(login_url='login')
def export_results_to_excel(request, school_class_id, term_id, session_id):
    # Fetch data (same logic as in your original view)
    school_class = SchoolClass.objects.get(id=school_class_id)
    term = Term.objects.get(id=term_id)
    session = Session.objects.get(id=session_id)
    results_data = []  # Fetch this using your existing logic

    # Create a workbook and worksheet
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = f"{school_class.name} Results"

    # Add headers
    sheet.append(["Class", school_class.name])
    sheet.append(["Term", term.name, "Session", session.name])
    sheet.append([])  # Blank row

    # Create subject headers
    headers = ["Names/Subjects"]
    if results_data:
        for result in results_data[0]['results']:
            subject = result['subject']['name']
            headers.extend([f"{subject} - 1st C.A", f"{subject} - 2nd C.A", f"{subject} - Exams", f"{subject} - Total", f"{subject} - Grade"])

    sheet.append(headers)

    # Add student results
    for data in results_data:
        row = [data['student']['full_name']]
        for result in data['results']:
            row.extend([
                result['ca1_marks'],
                result['ca2_marks'],
                result['exam_marks'],
                result['total_marks'],
                result['grade'],
            ])
        sheet.append(row)

    # Adjust column alignment and widths
    for col in sheet.columns:
        for cell in col:
            cell.alignment = Alignment(horizontal="center", vertical="center")
        col_width = max(len(str(cell.value or "")) for cell in col) + 2
        sheet.column_dimensions[col[0].column_letter].width = col_width

    # Generate response
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response['Content-Disposition'] = f'attachment; filename="{school_class.name}_results.xlsx"'
    workbook.save(response)

    return response



@login_required(login_url='login')
def result_entry_tahfeez(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        term_id = request.POST.get('term')
        session_id = request.POST.get('session')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if term_id and session_id and class_id and subject_id:
            term = get_object_or_404(Term, pk=term_id)
            session = get_object_or_404(Session, pk=session_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)
            students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

            if 'save_results' in request.POST:
                for student in students:
                    # Ensure that marks are integers, defaulting to 0 if invalid or missing
                    marks = request.POST.get(f'marks_{student.id}', '0')


                    # Use int() conversion directly and handle exceptions
                    try:
                        marks = int(marks)
                    except ValueError:
                        marks = 0



                    # Check if result already exists
                    if TahfeezResult.objects.filter(
                        student=student,
                        subject=subject,
                        class_assigned=school_class,
                        session=session,
                        term=term
                    ).exists():
                        messages.warning(request, f"Result for {student.first_name} {student.last_name} already exists.")
                    else:
                        # Create a new result if it doesn't exist
                        TahfeezResult.objects.create(
                            student=student,
                            subject=subject,
                            class_assigned=school_class,
                            session=session,
                            term=term,
                            marks=marks,

                        )

                messages.success(request, "Results processed. Check warnings for existing records.")
                return redirect('result_entry_tahfeez')

            return render(request, 'src/result_entry_tahfeez.html', {
                'subjects': subjects,
                'classes': classes,
                'sessions': sessions,
                'terms': terms,
                'students': students,
                'selected_term': term,
                'selected_session': session,
                'selected_class': school_class,
                'selected_subject': subject,
                'include_inactive': include_inactive,
            })

    return render(request, 'src/result_entry_tahfeez.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


@login_required(login_url='login')
def result_update_tahfeez(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        term_id = request.POST.get('term')
        session_id = request.POST.get('session')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if term_id and session_id and class_id and subject_id:
            term = get_object_or_404(Term, pk=term_id)
            session = get_object_or_404(Session, pk=session_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)
            students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

            # Load existing results for the selected session, term, class, and subject
            results = TahfeezResult.objects.filter(
                session=session, term=term, class_assigned=school_class, subject=subject
            )
            if not include_inactive:
                results = results.filter(student__status='active')

            # If the save button is clicked, update the results
            if 'save_results' in request.POST:
                for result in results:
                    # Ensure that marks are integers, defaulting to 0 if invalid or missing
                    marks = request.POST.get(f'marks_{result.student.id}', '0')


                    # Use int() conversion directly and handle exceptions
                    try:
                        result.marks = int(marks)
                    except ValueError:
                        result.ca1_marks = 0



                    result.save()

                messages.success(request, "Results successfully updated.")
                return redirect('result_update_tahfeez')

            return render(request, 'src/result_update_tahfeez.html', {
                'subjects': subjects,
                'classes': classes,
                'sessions': sessions,
                'terms': terms,
                'students': students,
                'results': results,
                'selected_term': term,
                'selected_session': session,
                'selected_class': school_class,
                'selected_subject': subject,
                'include_inactive': include_inactive,
            })

    return render(request, 'src/result_update_tahfeez.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })



@login_required(login_url='login')
def select_class_for_result_tahfeez(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')

        if session_id and term_id and class_id:
            url = reverse('display_class_results_tahfeez', args=[session_id, term_id, class_id])
            if request.POST.get('include_inactive') == 'on':
                url += '?include_inactive=1'
            return redirect(url)

    return render(request, 'src/select_class_for_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })




@login_required(login_url='login')
def display_class_results_tahfeez(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    school_config = SchoolConfig.objects.last()

    results_data = []

    for student in students:
        # Fetch all results for the student
        student_results = TahfeezResult.objects.filter(
            session=session,
            term=term,
            class_assigned=school_class,
            student=student
        )

        # Calculate total marks and grade
        total_marks = student_results.aggregate(total=Sum('marks'))['total'] or 0
        num_subjects = student_results.count()
        average_marks = total_marks / num_subjects if num_subjects > 0 else 0

        if student_results:
            overall_grade = student_results[0].grade
            class_position = student_results[0].class_position
        else:
            overall_grade = "Invalid Marks"
            class_position = "N/A"

        # Comments based on average score
        if 76 <= total_marks <= 100:
            english_comment = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            arabic_comment_male = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            arabic_comment_female = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif 70 <= total_marks <= 76:
            english_comment = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            arabic_comment_male = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            arabic_comment_female = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif 65 <= total_marks <= 70:
            english_comment = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
            arabic_comment_male = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
            arabic_comment_female = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
        elif 60 <= total_marks <= 65:
            english_comment = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            arabic_comment_male = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif 55 <= total_marks <= 60:
            english_comment = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            arabic_comment_male = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif 50 <= total_marks <= 55:
            english_comment = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
            arabic_comment_male = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
        elif 46 <= total_marks <= 50:
            english_comment = "A GOOD RESULT, TRY HARDER NEXT TERM."
            arabic_comment_male = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        elif 43 <= total_marks <= 46:
            english_comment = "A GOOD RESULT, TRY HARDER NEXT TERM."
            arabic_comment_male = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        elif 39 <= total_marks <= 43:
            english_comment = "A GOOD RESULT, TRY HARDER NEXT TERM."
            arabic_comment_male = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
            arabic_comment_female = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
        elif 0 <= total_marks <= 39:
            english_comment = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
            arabic_comment_male = "تقدير ضعيف،يرجى منه التقدم"
            arabic_comment_female = "تقدير ضعيف، يرجى منها التقدم"
        else:
            english_comment = "Invalid score."
            arabic_comment_male = arabic_comment_female = "درجة غير صالحة."

        # Determine gender-specific Arabic comment
        if student.gender == "Male":
            comments = f"{english_comment}\n{arabic_comment_male}"
        elif student.gender == "Female":
            comments = f"{english_comment}\n{arabic_comment_female}"
        else:
            comments = f"{english_comment}\nUnknown gender for Arabic comment."

        # Add results data for this student
        results_data.append({
            'student': student,
            'results': [
                {
                    'subject': result.subject,
                    'marks': result.marks,
                    'grade': result.grade
                }
                for result in student_results
            ],
            'total_marks': total_marks,
            'average_marks': average_marks,
            'overall_grade': overall_grade,
            'class_position': class_position,
            'comments': comments
        })

    return render(request, 'src/display_class_results_tahfeez.html', {
        'session': session,
        'term': term,
        'school_class': school_class,
        'results_data': results_data,
        'school_config': school_config,
    })



@login_required(login_url='login')
def delete_result(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()
    students = Student.objects.all()
    subjects = Subject.objects.all()

    if request.method == 'POST':
        # Collect filter parameters from the form
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subjects')  # Fixed name
        student_id = request.POST.get('student')

        # Start building the query dynamically using Q objects
        query = Q()
        if session_id:
            query &= Q(session_id=session_id)
        if term_id:
            query &= Q(term_id=term_id)
        if class_id:
            query &= Q(class_assigned_id=class_id)
        if subject_id:
            query &= Q(subject_id=subject_id)
        if student_id:
            query &= Q(student_id=student_id)

        # Check if any filters were applied
        if query:
            deleted_count, _ = Result.objects.filter(query).delete()
            if deleted_count > 0:
                messages.success(request, f"{deleted_count} result(s) successfully deleted.")
            else:
                messages.info(request, "No results found for the given criteria.")
        else:
            messages.error(request, "Please select at least one filter to delete results.")

        return redirect('delete_results')  # Redirect to avoid resubmission

    return render(request, 'src/delete_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
        'subjects': subjects,
        'students': students,
    })


@login_required(login_url='login')
def delete_result_tahfeez(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()
    students = Student.objects.all()
    subjects = Subject.objects.all()

    if request.method == 'POST':
        # Collect filter parameters from the form
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subjects')  # Fixed name
        student_id = request.POST.get('student')

        # Start building the query dynamically using Q objects
        query = Q()
        if session_id:
            query &= Q(session_id=session_id)
        if term_id:
            query &= Q(term_id=term_id)
        if class_id:
            query &= Q(class_assigned_id=class_id)
        if subject_id:
            query &= Q(subject_id=subject_id)
        if student_id:
            query &= Q(student_id=student_id)

        # Check if any filters were applied
        if query:
            deleted_count, _ = TahfeezResult.objects.filter(query).delete()
            if deleted_count > 0:
                messages.success(request, f"{deleted_count} result(s) successfully deleted.")
            else:
                messages.info(request, "No results found for the given criteria.")
        else:
            messages.error(request, "Please select at least one filter to delete results.")

        return redirect('delete_result_tahfeez')  # Redirect to avoid resubmission

    return render(request, 'src/delete_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
        'subjects': subjects,
        'students': students,
    })


# ============================================================
# EYFS (Kindergarten & Reception) assessments
# ============================================================

@login_required(login_url='login')
def select_class_for_eyfs(request):
    classes = _eyfs_classes_qs()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')

        if session_id and term_id and class_id:
            url = reverse('display_class_eyfs_results', args=[session_id, term_id, class_id])
            if request.POST.get('include_inactive') == 'on':
                url += '?include_inactive=1'
            return redirect(url)

    return render(request, 'src/select_class_for_eyfs.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


@login_required(login_url='login')
def eyfs_entry(request):
    classes = _eyfs_classes_qs()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    context = {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    }

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if session_id and term_id and class_id:
            session = get_object_or_404(Session, pk=session_id)
            term = get_object_or_404(Term, pk=term_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            term_number = _term_number(term)

            students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
            skills_qs = list(
                _eyfs_skills_for(term_number, school_class)
                .select_related('area')
                .order_by('area__order', 'order')
            )

            if 'save_results' in request.POST:
                for student in students:
                    for skill in skills_qs:
                        rating = request.POST.get(f'rating_{student.id}_{skill.id}', '').strip().upper()
                        if rating in ('E', 'D', 'S'):
                            EYFSAssessment.objects.update_or_create(
                                student=student, skill=skill, session=session, term=term,
                                defaults={'rating': rating, 'class_assigned': school_class},
                            )
                    comment = request.POST.get(f'comment_{student.id}', '')
                    next_steps = request.POST.get(f'next_steps_{student.id}', '')
                    EYFSReportComment.objects.update_or_create(
                        student=student, session=session, term=term,
                        defaults={
                            'teacher_comment': comment,
                            'next_steps_at_home': next_steps,
                            'class_assigned': school_class,
                        },
                    )
                messages.success(request, "EYFS assessments saved.")

            areas = {}
            for skill in skills_qs:
                areas.setdefault(skill.area, []).append(skill)
            areas = sorted(areas.items(), key=lambda pair: pair[0].order)

            ratings = {
                (sid, skid): rating
                for sid, skid, rating in EYFSAssessment.objects.filter(
                    session=session, term=term, class_assigned=school_class
                ).values_list('student_id', 'skill_id', 'rating')
            }
            comments = {
                c.student_id: c
                for c in EYFSReportComment.objects.filter(session=session, term=term, class_assigned=school_class)
            }

            context.update({
                'students': students,
                'areas': areas,
                'ratings': ratings,
                'comments': comments,
                'selected_session': session,
                'selected_term': term,
                'selected_class': school_class,
                'include_inactive': include_inactive,
            })

    return render(request, 'src/eyfs_entry.html', context)


@login_required(login_url='login')
def download_eyfs_template(request):
    """Download an Excel template for a class/term with one E/D/S dropdown column per skill."""
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.utils import get_column_letter

    if request.method != 'POST':
        messages.error(request, "Please select a class and term from the upload page first.")
        return redirect('upload_eyfs_results')

    class_id = request.POST.get('class_assigned')
    term_id = request.POST.get('term')
    include_inactive = request.POST.get('include_inactive') == 'on'

    if not (class_id and term_id):
        messages.error(request, "Please select a class and term first.")
        return redirect('upload_eyfs_results')

    school_class = get_object_or_404(SchoolClass, pk=class_id)
    term = get_object_or_404(Term, pk=term_id)
    term_number = _term_number(term)

    students = _active_roster(
        Student.objects.filter(enrolled_class=school_class).order_by('first_name', 'last_name'),
        include_inactive,
    )
    if not students.exists():
        messages.warning(request, f"No students found in {school_class.name}. Please add students first.")
        return redirect('upload_eyfs_results')

    skills = list(
        _eyfs_skills_for(term_number, school_class).select_related('area').order_by('area__order', 'order')
    )
    if not skills:
        messages.error(request, f"No EYFS skills are set up yet for {term.name}.")
        return redirect('upload_eyfs_results')

    wb = Workbook()
    ws = wb.active
    ws.title = f"{school_class.name}_EYFS"[:31]

    header_font = Font(bold=True, color="FFFFFF", size=10)
    header_fill = PatternFill(start_color="7A1F33", end_color="7A1F33", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin'),
    )

    base_headers = ["Student ID", "First Name", "Last Name"]
    skill_headers = [skill.name for skill in skills]
    tail_headers = ["Teacher's Comment", "Next Steps at Home"]
    headers = base_headers + skill_headers + tail_headers

    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
        if len(base_headers) < col_idx <= len(base_headers) + len(skill_headers):
            skill = skills[col_idx - len(base_headers) - 1]
            cell.comment = Comment(f"{skill.area.name} - enter E, D or S", "System")

    for row_idx, student in enumerate(students, start=2):
        ws.cell(row=row_idx, column=1, value=student.id).border = thin_border
        ws.cell(row=row_idx, column=2, value=student.first_name).border = thin_border
        ws.cell(row=row_idx, column=3, value=student.last_name).border = thin_border
        for col_idx in range(4, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx, value="")
            cell.border = thin_border
            cell.alignment = Alignment(horizontal="center")

    first_skill_col = len(base_headers) + 1
    last_skill_col = len(base_headers) + len(skill_headers)
    last_row = len(students) + 1

    dv = DataValidation(type="list", formula1='"E,D,S"', allow_blank=True, showErrorMessage=True)
    dv.error = "Please enter E, D or S"
    dv.errorTitle = "Invalid rating"
    ws.add_data_validation(dv)
    for col_idx in range(first_skill_col, last_skill_col + 1):
        col_letter = get_column_letter(col_idx)
        dv.add(f"{col_letter}2:{col_letter}{last_row}")

    ws.column_dimensions['A'].width = 12
    ws.column_dimensions['B'].width = 18
    ws.column_dimensions['C'].width = 18
    for col_idx in range(first_skill_col, last_skill_col + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 16
    ws.column_dimensions[get_column_letter(last_skill_col + 1)].width = 32
    ws.column_dimensions[get_column_letter(last_skill_col + 2)].width = 32
    ws.freeze_panes = 'D2'

    instructions_sheet = wb.create_sheet("Instructions")
    instructions = [
        ["INSTRUCTIONS FOR UPLOADING EYFS ASSESSMENTS"],
        [""],
        ["1. DO NOT modify the Student ID, First Name, or Last Name columns"],
        ["2. DO NOT rename, remove or reorder the skill column headers"],
        ["3. For each skill, enter one of:"],
        ["   E = Emerging (needs support)"],
        ["   D = Developing (with some help)"],
        ["   S = Secure (confident and independent)"],
        ["4. Leave a cell empty if that skill hasn't been assessed yet"],
        ["5. Teacher's Comment / Next Steps at Home are free text, one per student"],
        ["6. Save the file before uploading"],
        [""],
        ["Class:", school_class.name],
        ["Term:", term.name],
        ["Number of Students:", len(students)],
    ]
    for row_idx, row_data in enumerate(instructions, start=1):
        for col_idx, value in enumerate(row_data, start=1):
            cell = instructions_sheet.cell(row=row_idx, column=col_idx, value=value)
            if row_idx == 1:
                cell.font = Font(bold=True, size=14)
    instructions_sheet.column_dimensions['A'].width = 55
    instructions_sheet.column_dimensions['B'].width = 20

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{school_class.name}_EYFS_{term.name}_template.xlsx"'
    wb.save(response)
    return response


@login_required(login_url='login')
def upload_eyfs_results(request):
    classes = _eyfs_classes_qs()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST' and request.FILES.get('excel_file'):
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        include_inactive = request.POST.get('include_inactive') == 'on'
        excel_file = request.FILES.get('excel_file')

        if not (session_id and term_id and class_id):
            messages.error(request, "Please select session, term and class.")
            return redirect('upload_eyfs_results')

        session = get_object_or_404(Session, pk=session_id)
        term = get_object_or_404(Term, pk=term_id)
        school_class = get_object_or_404(SchoolClass, pk=class_id)
        term_number = _term_number(term)

        skills_by_name = {
            skill.name: skill for skill in _eyfs_skills_for(term_number, school_class)
        }

        workbook = openpyxl.load_workbook(excel_file)
        worksheet = workbook.active

        header_row = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True))
        comment_col = next_steps_col = None
        skill_cols = {}
        for idx, header in enumerate(header_row):
            if header in skills_by_name:
                skill_cols[idx] = skills_by_name[header]
            elif header == "Teacher's Comment":
                comment_col = idx
            elif header == "Next Steps at Home":
                next_steps_col = idx

        saved = 0
        for row in worksheet.iter_rows(min_row=2, values_only=True):
            student_id = row[0]
            if not student_id:
                continue
            try:
                student = Student.objects.get(id=student_id, enrolled_class=school_class)
            except Student.DoesNotExist:
                messages.error(request, f"Student with ID {student_id} not found in {school_class}.")
                continue

            if not include_inactive and student.status != 'active':
                messages.warning(request, f"Skipped {student.first_name} {student.last_name} - inactive.")
                continue

            for idx, skill in skill_cols.items():
                value = row[idx] if idx < len(row) else None
                if value is None or str(value).strip() == '':
                    continue
                rating = str(value).strip().upper()
                if rating in ('E', 'D', 'S'):
                    EYFSAssessment.objects.update_or_create(
                        student=student, skill=skill, session=session, term=term,
                        defaults={'rating': rating, 'class_assigned': school_class},
                    )

            comment = str(row[comment_col]).strip() if comment_col is not None and row[comment_col] else ''
            next_steps = str(row[next_steps_col]).strip() if next_steps_col is not None and row[next_steps_col] else ''
            if comment or next_steps:
                EYFSReportComment.objects.update_or_create(
                    student=student, session=session, term=term,
                    defaults={
                        'teacher_comment': comment,
                        'next_steps_at_home': next_steps,
                        'class_assigned': school_class,
                    },
                )
            saved += 1

        messages.success(request, f"EYFS assessments uploaded for {saved} student(s).")
        return redirect('upload_eyfs_results')

    return render(request, 'src/upload_eyfs_results.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


def _split_eyfs_areas(area_rows):
    """Split areas (in order) into two columns of roughly equal height so the
    report fits on a single A4 page. Each area counts its skills + 1 header row."""
    total = sum(len(a['rows']) + 1 for a in area_rows)
    left, right, left_count = [], [], 0
    for area in area_rows:
        size = len(area['rows']) + 1
        if not right and left_count + size / 2 <= total / 2:
            left.append(area)
            left_count += size
        else:
            right.append(area)
    return [left, right]


def _build_eyfs_results_data(session, term, school_class, students):
    term_number = _term_number(term)
    skills_qs = (
        _eyfs_skills_for(term_number, school_class)
        .select_related('area')
        .order_by('area__order', 'order')
    )

    areas = {}
    for skill in skills_qs:
        areas.setdefault(skill.area, []).append(skill)
    areas = sorted(areas.items(), key=lambda pair: pair[0].order)

    results_data = []
    for student in students:
        ratings = {
            a.skill_id: a.rating
            for a in EYFSAssessment.objects.filter(
                student=student, session=session, term=term, class_assigned=school_class
            )
        }
        area_rows = [
            {
                'area': area,
                'rows': [{'skill': skill, 'rating': ratings.get(skill.id, '')} for skill in skills],
            }
            for area, skills in areas
        ]

        comment = EYFSReportComment.objects.filter(
            student=student, session=session, term=term, class_assigned=school_class
        ).first()

        results_data.append({
            'student': student,
            'area_rows': area_rows,
            'area_columns': _split_eyfs_areas(area_rows),
            'teacher_comment': comment.teacher_comment if comment else '',
            'next_steps_at_home': comment.next_steps_at_home if comment else '',
        })
    return results_data


@login_required(login_url='login')
def display_class_eyfs_results(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    school_config = SchoolConfig.objects.last()

    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    total_students = students.count()

    results_data = _build_eyfs_results_data(session, term, school_class, students)

    header_image_url = None
    signature_image_url = None
    if school_config and school_config.header_image:
        header_image_url = request.build_absolute_uri(school_config.header_image.url)
    if school_config and school_config.signature_image:
        signature_image_url = request.build_absolute_uri(school_config.signature_image.url)

    return render(request, 'src/display_class_eyfs_results.html', {
        'session': session,
        'term': term,
        'school_class': school_class,
        'results_data': results_data,
        'school_config': school_config,
        'total_students': total_students,
        'header_image_url': header_image_url,
        'signature_image_url': signature_image_url,
        'include_inactive': include_inactive,
    })


@login_required(login_url='login')
def download_single_eyfs_pdf(request, student_id, session_id, term_id, class_id):
    student = get_object_or_404(Student, pk=student_id)
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    school_config = SchoolConfig.objects.last()

    results_data = _build_eyfs_results_data(session, term, school_class, [student])

    header_image_url = None
    signature_image_url = None
    if school_config and school_config.header_image:
        header_image_url = f"file://{school_config.header_image.path}"
    if school_config and school_config.signature_image:
        signature_image_url = f"file://{school_config.signature_image.path}"

    html_string = render_to_string('src/display_class_eyfs_results.html', {
        'session': session,
        'term': term,
        'school_class': school_class,
        'results_data': results_data,
        'school_config': school_config,
        'total_students': Student.objects.filter(enrolled_class=school_class).count(),
        'header_image_url': header_image_url,
        'signature_image_url': signature_image_url,
    })

    pdf = HTML(string=html_string, base_url=request.build_absolute_uri('/')).write_pdf()
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{student.first_name}_{student.last_name}_EYFS.pdf"'
    return response


@login_required(login_url='login')
def download_all_eyfs_pdf(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    school_config = SchoolConfig.objects.last()

    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

    header_image_url = None
    signature_image_url = None
    if school_config and school_config.header_image:
        header_image_url = f"file://{school_config.header_image.path}"
    if school_config and school_config.signature_image:
        signature_image_url = f"file://{school_config.signature_image.path}"

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zip_file:
        for student in students:
            results_data = _build_eyfs_results_data(session, term, school_class, [student])
            html_string = render_to_string(
                'src/display_class_eyfs_results.html',
                {
                    'session': session,
                    'term': term,
                    'school_class': school_class,
                    'results_data': results_data,
                    'school_config': school_config,
                    'total_students': students.count(),
                    'header_image_url': header_image_url,
                    'signature_image_url': signature_image_url,
                },
                request=request,
            )
            pdf = HTML(string=html_string, base_url=request.build_absolute_uri('/')).write_pdf()
            filename = f"{student.first_name}_{student.last_name}_{student.admission_number}_EYFS.pdf"
            zip_file.writestr(filename, pdf)

    zip_buffer.seek(0)
    response = HttpResponse(zip_buffer, content_type='application/zip')
    response['Content-Disposition'] = 'attachment; filename="all_eyfs_results.zip"'
    return response


# Mid term


@login_required(login_url='login')
def upload_midterm_results(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        excel_file = request.FILES.get('excel_file')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if session_id and term_id and class_id and subject_id and excel_file:
            session = get_object_or_404(Session, pk=session_id)
            term = get_object_or_404(Term, pk=term_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)

            workbook = openpyxl.load_workbook(excel_file)
            worksheet = workbook.active

            max_score = session.midterm_max_score

            for row in worksheet.iter_rows(min_row=2, values_only=True):
                student_id, score, achievement = row[0], row[2], row[3]

                try:
                    score_value = int(score)
                except (TypeError, ValueError):
                    messages.error(request, f"Student {student_id}: score {score!r} is not a number, skipped.")
                    continue
                if not (0 <= score_value <= max_score):
                    messages.error(
                        request,
                        f"Student {student_id}: score {score_value} is outside 0-{max_score} for "
                        f"{session.name} and was skipped."
                    )
                    continue

                try:
                    student = Student.objects.get(id=student_id, enrolled_class=school_class)

                    if not include_inactive and student.status != 'active':
                        messages.warning(request, f"Skipped {student.first_name} {student.last_name} — inactive. Check 'Include inactive students' to update inactive students too.")
                        continue

                    # Check if result already exists
                    if not MidTermResult.objects.filter(
                        student=student,
                        subject=subject,
                        class_assigned=school_class,
                        session=session,
                        term=term
                    ).exists():
                        # Create a new midterm result
                        MidTermResult.objects.create(
                            student=student,
                            subject=subject,
                            class_assigned=school_class,
                            session=session,
                            term=term,
                            score=score_value,
                            achievement=achievement,
                        )
                    else:
                        messages.warning(request, f"Midterm result for {student.first_name} {student.last_name} already exists.")
                except Student.DoesNotExist:
                    messages.error(request, f"Student with ID {student_id} not found.")

            messages.success(request, "Midterm results successfully uploaded.")
            return redirect('upload_midterm_results')

    return render(request, 'src/upload_midterm_results.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })



@login_required(login_url='login')
def bulk_midterm_result_update(request):
    subjects = Subject.objects.all()
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        term_id = request.POST.get('term')
        session_id = request.POST.get('session')
        class_id = request.POST.get('class_assigned')
        subject_id = request.POST.get('subject')
        include_inactive = request.POST.get('include_inactive') == 'on'

        if term_id and session_id and class_id and subject_id:
            term = get_object_or_404(Term, pk=term_id)
            session = get_object_or_404(Session, pk=session_id)
            school_class = get_object_or_404(SchoolClass, pk=class_id)
            subject = get_object_or_404(Subject, pk=subject_id)
            students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)

            # Load or create results for students in this session, term, class, and subject
            results = []
            for student in students:
                result, created = MidTermResult.objects.get_or_create(
                    student=student, session=session, term=term, class_assigned=school_class, subject=subject,
                    defaults={'score': 0, 'achievement': ''}
                )
                results.append(result)  

            # If the save button is clicked, update the results
            if 'save_results' in request.POST:
                max_score = session.midterm_max_score
                skipped = []
                for result in results:
                    # Get score and achievement from form inputs
                    score = request.POST.get(f'score_{result.student.id}', '0')
                    achievement = request.POST.get(f'achievement_{result.student.id}', '')

                    # Convert score to integer safely
                    try:
                        score_value = int(score)
                    except ValueError:
                        score_value = None

                    if score_value is None or not (0 <= score_value <= max_score):
                        skipped.append(f'{result.student.first_name} {result.student.last_name} ({score})')
                        continue

                    result.score = score_value
                    result.achievement = achievement.strip()  # Ensure no extra spaces
                    result.save()

                if skipped:
                    messages.error(
                        request,
                        f"Skipped {len(skipped)} score(s) outside 0-{max_score} for {session.name}: " + ", ".join(skipped)
                    )
                messages.success(request, "Mid-Term Results successfully updated.")
                return redirect('bulk_update_midterm_results')

            return render(request, 'src/bulk_update_midterm_results.html', {
                'subjects': subjects,
                'classes': classes,
                'sessions': sessions,
                'terms': terms,
                'students': students,
                'results': results,
                'selected_term': term,
                'selected_session': session,
                'selected_class': school_class,
                'selected_subject': subject,
                'include_inactive': include_inactive,
            })

    return render(request, 'src/bulk_update_midterm_results.html', {
        'subjects': subjects,
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })


@login_required(login_url='login')
def select_class_for_midterm_result(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')

        if session_id and term_id and class_id:
            url = reverse('display_midterm_results', args=[session_id, term_id, class_id])
            if request.POST.get('include_inactive') == 'on':
                url += '?include_inactive=1'
            return redirect(url)

    return render(request, 'src/select_class_for_midterm_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
    })

@login_required(login_url='login')
def display_midterm_results(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    school_config = SchoolConfig.objects.last()

    results_data = [
        _build_midterm_result_data(session, term, school_class, student)
        for student in students
    ]

    return render(request, 'src/display_midterm_results.html', {
        'session': session,
        'term': term,
        'school_class': school_class,
        'results_data': results_data,
        'school_config': school_config,
        'include_inactive': include_inactive,
        'water_mark_logo': Picture.objects.get(title='logo'),
    })


@login_required(login_url='login')
def delete_midterm_result(request):
    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()
    terms = Term.objects.all()
    students = Student.objects.all()

    if request.method == 'POST':
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class_assigned')
        student_id = request.POST.get('student')

        query = Q()
        if session_id:
            query &= Q(session_id=session_id)
        if term_id:
            query &= Q(term_id=term_id)
        if class_id:
            query &= Q(class_assigned_id=class_id)
        if student_id:
            query &= Q(student_id=student_id)

        if query:
            deleted_count, _ = MidTermResult.objects.filter(query).delete()
            if deleted_count > 0:
                messages.success(request, f"{deleted_count} mid-term result(s) successfully deleted.")
            else:
                messages.info(request, "No mid-term results found for the given criteria.")
        else:
            messages.error(request, "Please select at least one filter.")

        return redirect('delete_midterm_result')

    return render(request, 'src/delete_midterm_result.html', {
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
        'students': students,
    })


def _build_midterm_result_data(session, term, school_class, student):
    from src.midterm_grading import describe_label, get_midterm_bands, label_for_score

    midterm_results = MidTermResult.objects.filter(
        session=session,
        term=term,
        class_assigned=school_class,
        student=student
    )

    total_score = sum(result.score for result in midterm_results)
    num_subjects = midterm_results.count()
    average_score = total_score / num_subjects if num_subjects > 0 else 0

    max_score = session.midterm_max_score
    bands = get_midterm_bands(max_score)

    student_results = []
    total_chars = 0
    for result in midterm_results:
        student_results.append({
            'subject': result.subject,
            'score': result.score,
            'achievement': result.achievement,
        })
        total_chars += len(result.achievement or '')

    # Scale the font size down as the amount of comment text grows,
    # so a single student's report still fits on one A4 page.
    if total_chars > 2600:
        font_size = 7
    elif total_chars > 2000:
        font_size = 8
    elif total_chars > 1400:
        font_size = 9
    elif total_chars > 800:
        font_size = 10
    else:
        font_size = 11

    return {
        'student': student,
        'results': student_results,
        'average_score': average_score,
        'font_size': font_size,
        'max_score': max_score,
        'bands': bands,
        # Computed here (not re-derived in the template) so the per-row tick
        # marks and this overall label can never drift out of sync with
        # each other again.
        'overall_effort': describe_label(label_for_score(average_score, bands)),
    }


@login_required(login_url='login')
def download_all_midterm_results_pdf(request, session_id, term_id, class_id):
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    include_inactive = request.GET.get('include_inactive') == '1'
    students = _active_roster(Student.objects.filter(enrolled_class=school_class), include_inactive)
    school_config = SchoolConfig.objects.last()
    water_mark_logo = Picture.objects.get(title='logo')

    zip_buffer = BytesIO()

    with zipfile.ZipFile(zip_buffer, 'w') as zip_file:
        for student in students:
            data = _build_midterm_result_data(session, term, school_class, student)

            html_string = render_to_string(
                'src/display_midterm_results.html',
                {
                    'session': session,
                    'term': term,
                    'school_class': school_class,
                    'results_data': [data],
                    'school_config': school_config,
                    'water_mark_logo': water_mark_logo,
                },
                request=request
            )

            pdf = HTML(
                string=html_string,
                base_url=request.build_absolute_uri('/')
            ).write_pdf()

            filename = f"{student.first_name}_{student.last_name}_{student.admission_number}.pdf"
            zip_file.writestr(filename, pdf)

    zip_buffer.seek(0)

    response = HttpResponse(zip_buffer, content_type='application/zip')
    response['Content-Disposition'] = 'attachment; filename="all_midterm_results.zip"'
    return response


@login_required(login_url='login')
def download_single_midterm_result_pdf(request, student_id, session_id, term_id, class_id):
    student = get_object_or_404(Student, pk=student_id)
    session = get_object_or_404(Session, pk=session_id)
    term = get_object_or_404(Term, pk=term_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id)
    school_config = SchoolConfig.objects.last()
    water_mark_logo = Picture.objects.get(title='logo')

    data = _build_midterm_result_data(session, term, school_class, student)

    html_string = render_to_string(
        'src/display_midterm_results.html',
        {
            'session': session,
            'term': term,
            'school_class': school_class,
            'results_data': [data],
            'school_config': school_config,
            'water_mark_logo': water_mark_logo,
        },
        request=request
    )

    pdf = HTML(
        string=html_string,
        base_url=request.build_absolute_uri('/')
    ).write_pdf()

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{student.first_name}_{student.last_name}_midterm.pdf"'
    return response

def payment_entry(request):
    return render(request, "src/payment_entry.html")


# views.py (corrected)
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.conf import settings
from django.db.models import Sum
from decimal import Decimal
import uuid
import requests




from decimal import Decimal
from django.shortcuts import render, redirect
from django.contrib import messages
from django.db.models import Sum


def public_payment(request):
    sessions = Session.objects.all()

    if request.method == "POST":
        email = request.POST.get("email")
        student_numbers = request.POST.get("students", "").split(",")
        session_id = request.POST.get("session")

        term_group = request.POST.get("term_group")      # first | second | third
        student_type = request.POST.get("student_type")  # new | returning
        transport = request.POST.get("transport") == "on"

        if not all([email, student_numbers, session_id, term_group, student_type]):
            messages.error(request, "Please fill in all required fields.")
            return redirect("public_payment")

        try:
            session = Session.objects.get(id=session_id)

            # 🔹 Resolve Term from term_group
            if term_group == "first":
                term = Term.objects.get(name__icontains="First", session=session)
            elif term_group == "second":
                term = Term.objects.get(name__icontains="Second", session=session)
            else:
                term = Term.objects.get(name__icontains="Third", session=session)

            # 🔹 Clean admission numbers
            student_numbers = [n.strip() for n in student_numbers if n.strip()]
            students = Student.objects.filter(admission_number__in=student_numbers)

            if students.count() != len(student_numbers):
                messages.error(
                    request,
                    f"Some admission numbers were not found. "
                    f"Found {students.count()} out of {len(student_numbers)} students."
                )
                return redirect("public_payment")

            breakdown = []
            grand_total = Decimal("0.00")

            for student in students:
                # 🔹 Get fee structure
                fee = FeeStructure.objects.filter(
                    section=student.enrolled_class.section,
                    session=session,
                    term_group=term_group,
                    student_type=student_type,
                    transport=transport,
                ).first()

                if not fee:
                    messages.error(
                        request,
                        f"No fee structure found for {student} "
                        f"({student.enrolled_class.section}, {term_group}, {student_type})"
                    )
                    return redirect("public_payment")

                # 🔹 TOTAL PAID (cash + bank + card + waiver records if any)
                total_paid = Payment.objects.filter(
                    student=student,
                    fee_structure=fee,
                    session=session,
                    term=term,
                ).aggregate(total=Sum("amount_paid"))["total"] or Decimal("0.00")

                raw_balance = fee.total_amount - total_paid
                raw_balance = max(raw_balance, Decimal("0.00"))

                # 🔹 GET TUITION COMPONENT
                tuition_component = fee.components.filter(
                    name__iexact="Tuition"
                ).first()

                tuition_amount = (
                    tuition_component.amount if tuition_component else Decimal("0.00")
                )

                # 🔹 APPLY WAIVER (TUITION ONLY)
                waiver = FeeWaiverApproval.objects.filter(
                    student=student,
                    session=session,
                    term=term,
                    status="active",
                ).first()

                waiver_percentage = 0
                waived_amount = Decimal("0.00")

                if waiver and tuition_amount > 0:
                    waiver_percentage = waiver.waiver_percentage
                    waived_amount = (
                        tuition_amount * Decimal(waiver_percentage) / Decimal("100")
                    ).quantize(Decimal("0.01"))

                # 🔹 DO NOT OVER-WAIVE
                waived_amount = min(waived_amount, raw_balance)

                net_balance = raw_balance - waived_amount
                net_balance = max(net_balance, Decimal("0.00"))

                grand_total += net_balance

                breakdown.append({
                    "student": student,
                    "section": student.enrolled_class.section,
                    "fee": fee.total_amount,
                    "tuition_fee": tuition_amount,
                    "paid": total_paid,
                    "raw_balance": raw_balance,
                    "waiver_percentage": waiver_percentage,
                    "waived_amount": waived_amount,
                    "balance": net_balance,
                })

            # 🔹 STORE PAYMENT CONTEXT
            request.session["payment_data"] = {
                "email": email,
                "session": session.id,
                "term": term.id,
                "students": student_numbers,
                "term_group": term_group,
                "student_type": student_type,
                "transport": transport,
                "grand_total": str(grand_total),
            }

            return render(request, "src/payment_breakdown.html", {
                "breakdown": breakdown,
                "grand_total": grand_total,
                "email": email,
                "session_name": session.name,
                "term_name": term.name,
            })

        except Exception as e:
            messages.error(request, f"An error occurred: {str(e)}")
            return redirect("public_payment")

    return render(request, "src/public_payment.html", {
        "sessions": sessions,
    })




from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
import uuid


def other_fee_payment(request):
    other_fees = OtherFeeStructure.objects.filter(active=True)

    if request.method == "POST":
        parent_email = request.POST.get("parent_email")
        reg_numbers_raw = request.POST.get("reg_numbers", "")
        fee_ids = request.POST.getlist("fees")
        payment_method = request.POST.get("payment_method")  # ✅ ADD

        # Clean reg numbers
        reg_numbers = [
            reg.strip()
            for reg in reg_numbers_raw.replace("\n", ",").split(",")
            if reg.strip()
        ]

        if not parent_email or not reg_numbers or not fee_ids or not payment_method:
            messages.error(request, "All fields are required.")
            return redirect("other_fee_payment")

        students = Student.objects.filter(admission_number__in=reg_numbers)
        fees = OtherFeeStructure.objects.filter(id__in=fee_ids, active=True)

        if students.count() != len(reg_numbers):
            messages.error(
                request,
                "One or more student registration numbers are invalid."
            )
            return redirect("other_fee_payment")

        if not fees.exists():
            messages.error(request, "No valid fee items selected.")
            return redirect("other_fee_payment")

        total_amount = sum(fee.amount for fee in fees) * students.count()

        with transaction.atomic():
            batch = PaymentBatch.objects.create(
                reference = str(uuid.uuid4()).upper(),
                parent_email=parent_email,
                amount_paid=total_amount,
                session=fees.first().session,
                term=fees.first().term,
                payment_channel=payment_method,  # ✅ ADD
                status="pending"
            )

            from wallet.services.payment_line_item_service import create_line_items_for_payment
            for student in students:
                for fee in fees:
                    payment = Payment.objects.create(
                        student=student,
                        other_fee=fee,
                        amount_paid=fee.amount,
                        payment_method=payment_method,
                        status="pending",
                        session=fee.session,
                        term=fee.term,
                        payment_batch=batch
                    )
                    create_line_items_for_payment(payment)

        request.session.pop("payment_data", None)
        request.session["payment_reference"] = batch.reference
        request.session["payment_method"] = payment_method  # ✅ ADD
        request.session.modified = True

        return redirect("initialize_paystack")

    return render(request, "src/other_fee_payment.html", {
        "other_fees": other_fees
    })


def initialize_paystack(request):
    try:
        # ===============================
        # 🔹 CASE 1: SCHOOL FEES (POST)
        # ===============================
        if request.method == "POST" and request.session.get("payment_data"):
            data = request.session.get("payment_data")

            payment_method = request.POST.get("payment_method")
            amount = Decimal(request.POST.get("pay_amount"))

            if not payment_method:
                messages.error(request, "Payment method not selected.")
                return redirect("public_payment")

            if amount <= 0:
                messages.error(request, "Invalid payment amount.")
                return redirect("public_payment")

            paystack_fee = calculate_paystack_fee(amount, payment_method)
            total_charge = amount + paystack_fee

            reference = uuid.uuid4().hex[:10].upper()

            session_obj = Session.objects.get(id=data["session"])
            term = Term.objects.get(id=data["term"])

            # ✅ CHANNEL SELECTION
            if payment_method == "card":
                channels = ["card"]
            else:
                channels = ["bank_transfer", "ussd"]

            batch = PaymentBatch.objects.create(
                reference=reference,
                parent_email=data["email"],
                amount_paid=amount,
                paystack_fee=paystack_fee,
                payment_channel=payment_method,
                session=session_obj,
                term=term,
                status="pending",
            )

        # ===============================
        # 🔹 CASE 2: OTHER FEES (GET)
        # ===============================
        elif request.method == "GET" and request.session.get("payment_reference"):
            reference = request.session.get("payment_reference")
            batch = PaymentBatch.objects.get(reference=reference)

            payment_method = request.session.get("payment_method", "card")

            if payment_method == "card":
                channels = ["card"]
            else:
                channels = ["bank_transfer", "ussd"]

            amount = batch.amount_paid
            paystack_fee = calculate_paystack_fee(amount, payment_method)
            total_charge = amount + paystack_fee

            batch.paystack_fee = paystack_fee
            batch.payment_channel = payment_method
            batch.save()

        else:
            messages.error(request, "Session expired. Please try again.")
            return redirect("payment_entry")

        # ===============================
        # 🔹 PAYSTACK INITIALIZATION
        # ===============================
        response = requests.post(
            "https://api.paystack.co/transaction/initialize",
            headers={
                "Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "email": batch.parent_email,
                "amount": int(total_charge * 100),
                "reference": batch.reference,
                "channels": channels,  # ✅ DYNAMIC
                "callback_url": request.build_absolute_uri("/school/pay/callback/"),
            },
        )

        res = response.json()

        if response.status_code == 200 and res.get("status"):
            return redirect(res["data"]["authorization_url"])

        messages.error(request, "Payment initialization failed.")
        return redirect("payment_entry")

    except Exception as e:
        messages.error(request, str(e))
        return redirect("payment_entry")




from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import render
from django.contrib import messages


def process_paystack_charge_success(paystack_data):
    """
    Single source of truth for turning a confirmed Paystack charge.success
    into Payment records - shared by paystack_callback (browser redirect)
    and paystack_webhook (server-to-server), so both paths run identical
    logic and neither can mark a batch successful without evidence.

    Idempotency is per-payment (Payment.transaction_reference's unique
    constraint), not a batch-level status read: if the callback and webhook
    race for the same charge, whichever writes first wins and the other's
    IntegrityError on that one student/fee is swallowed rather than rolling
    back every other payment in the same batch.
    """
    from django.db import IntegrityError
    from wallet.services.payment_service import create_payment_record

    reference = paystack_data['reference']
    amount_paid = Decimal(str(paystack_data['amount'])) / 100

    transaction_metadata = paystack_data.get('metadata', {})
    payment_data = transaction_metadata.get('payment_data', {})
    fee_type = payment_data.get('fee_type')
    students_info = payment_data.get('students', [])

    batch = PaymentBatch.objects.filter(reference=reference).first()
    if not batch:
        session = Session.objects.filter(id=payment_data.get('session_id')).first()
        term = Term.objects.filter(id=payment_data.get('term_id')).first()
        batch = PaymentBatch.objects.create(
            reference=reference,
            parent_email=paystack_data.get('customer', {}).get('email', ''),
            amount_paid=amount_paid,
            session=session,
            term=term,
            payment_channel=paystack_data.get('channel', 'card'),
            status='pending',
        )

    batch.webhook_attempts += 1
    batch.last_webhook_attempt = timezone.now()
    batch.save(update_fields=['webhook_attempts', 'last_webhook_attempt'])

    if batch.status == 'success':
        return batch

    # batch.payment_channel is the raw frontend value ("card"/"transfer") set
    # at initialize time - normalize it to Payment.payment_method's actual
    # choices (credit_card/bank_transfer) rather than writing the raw value
    # straight through, which silently didn't match any choice and made these
    # payments invisible to payment_method__in-based reports.
    payment_method = 'credit_card' if batch.payment_channel == 'card' else 'bank_transfer'

    logger.info('Processing Paystack charge %s: %d student(s) in metadata, fee_type=%s', reference, len(students_info), fee_type)

    for student_info in students_info:
        admission_number = student_info.get('admission_number')
        student = Student.objects.filter(admission_number=admission_number).first() if admission_number else None

        if not student:
            logger.warning('Paystack charge %s: no student found for admission number %s', reference, admission_number)
            continue

        if fee_type == 'school_fees':
            amount = Decimal(str(student_info.get('amount', 0)))
            if amount <= 0:
                continue

            fee_structure = None
            fee_structure_id = student_info.get('fee_structure_id')
            if fee_structure_id:
                fee_structure = FeeStructure.objects.filter(id=fee_structure_id).first()

            try:
                with transaction.atomic():
                    create_payment_record(
                        student=student,
                        amount=amount,
                        payment_method=payment_method,
                        session=batch.session,
                        term=batch.term,
                        transaction_reference=f"{reference}-{student.id}",
                        fee_structure=fee_structure,
                        batch=batch,
                        payment_metadata={'paystack_reference': reference, 'admission_number': admission_number},
                    )
                logger.info('Paystack charge %s: created payment for %s', reference, student.admission_number)
            except IntegrityError:
                logger.info('Paystack charge %s: payment for student %s already recorded, skipping', reference, student.id)
        else:
            for fee_item in student_info.get('fees', []):
                fee_amount = Decimal(str(fee_item.get('amount', 0)))
                if fee_amount <= 0:
                    continue

                other_fee = OtherFeeStructure.objects.filter(id=fee_item.get('id')).first()

                try:
                    with transaction.atomic():
                        create_payment_record(
                            student=student,
                            amount=fee_amount,
                            payment_method=payment_method,
                            session=batch.session,
                            term=batch.term,
                            transaction_reference=f"{reference}-{student.id}-{fee_item.get('id')}",
                            other_fee=other_fee,
                            batch=batch,
                            payment_metadata={
                                'paystack_reference': reference,
                                'admission_number': admission_number,
                                'fee_name': fee_item.get('name'),
                            },
                        )
                    logger.info('Paystack charge %s: created other-fee payment for %s (%s)', reference, student.admission_number, fee_item.get('name'))
                except IntegrityError:
                    logger.info('Paystack charge %s: payment for student %s fee %s already recorded, skipping', reference, student.id, fee_item.get('id'))

    if Payment.objects.filter(payment_batch=batch).exists():
        batch.status = 'success'
        batch.webhook_processed = True
        batch.save(update_fields=['status', 'webhook_processed'])
    else:
        logger.warning(
            'Paystack charge %s: no Payment rows created (fee_type=%s, %d student(s) in metadata) - '
            'batch left pending for investigation', reference, fee_type, len(students_info),
        )

    return batch


def paystack_callback(request):
    """Payment callback - verifies with Paystack, then delegates to process_paystack_charge_success"""
    from django.shortcuts import redirect
    from django.contrib import messages

    reference = request.GET.get("reference")

    if not reference:
        messages.error(request, 'No payment reference provided')
        return redirect('unified_payment')

    try:
        response = requests.get(
            f"https://api.paystack.co/transaction/verify/{reference}",
            headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"}
        )

        if response.status_code != 200:
            messages.error(request, 'Payment verification failed')
            return redirect('unified_payment')

        data = response.json()

        if not data.get('status') or data['data']['status'] != 'success':
            messages.error(request, 'Payment was not successful')
            return redirect('unified_payment')

        batch = process_paystack_charge_success(data['data'])

        if batch.status != 'success':
            messages.error(request, 'Payment received but could not be matched to a student - please contact the school office with your payment reference.')
            return redirect('unified_payment')

        messages.success(request, 'Payment successful!')
        return redirect('payment_receipt', reference=batch.reference)

    except Exception as e:
        logger.exception('Paystack callback error for reference %s: %s', reference, e)
        messages.error(request, f'Error processing payment: {str(e)}')
        return redirect('unified_payment')

def parent_dashboard(request):
    payments = None
    email = ""
    
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        
        if email:
            payments = Payment.objects.filter(
                payment_batch__parent_email=email,
                status="paid"
            ).select_related("student", "fee_structure", "session", "term", "payment_batch").order_by("-payment_date")
    
    return render(request, "src/parent_dashboard.html", {
        "payments": payments,
        "searched_email": email
    })



from decimal import Decimal
from django.db.models import Sum
from django.shortcuts import get_object_or_404, render

def payment_receipt(request, reference):
    """Display payment receipt - Updated for unified payment system"""
    from decimal import Decimal
    from django.db.models import Sum
    from django.shortcuts import get_object_or_404
    
    batch = get_object_or_404(PaymentBatch, reference=reference)

    payments = (
        Payment.objects
        .filter(payment_batch=batch)
        .select_related("student", "fee_structure", "other_fee", "session", "term")
    )

    school = SchoolConfig.objects.first()

    # 🔹 TOTAL WAIVER AMOUNT
    total_waiver = payments.filter(
        payment_method="waiver"
    ).aggregate(
        total=Sum("amount_paid")
    )["total"] or Decimal("0.00")

    # 🔹 TOTAL SCHOOL FEES (EXCLUDING WAIVER)
    school_total = payments.filter(
        fee_structure__isnull=False
    ).exclude(
        payment_method="waiver"
    ).aggregate(
        total=Sum("amount_paid")
    )["total"] or Decimal("0.00")

    # 🔹 TOTAL OTHER FEES
    other_fees_total = payments.filter(
        other_fee__isnull=False
    ).aggregate(
        total=Sum("amount_paid")
    )["total"] or Decimal("0.00")

    # 🔹 PAYSTACK FEE & PAYMENT METHOD (FROM BATCH)
    paystack_fee = batch.paystack_fee or Decimal("0.00")

    if batch.payment_channel == "card":
        payment_method = "Card"
    elif batch.payment_channel == "transfer":
        payment_method = "Bank Transfer / USSD"
    elif batch.payment_channel == "waiver":
        payment_method = "Fee Waiver"
    else:
        payment_method = "Online Payment"

    # 🔹 GRAND TOTAL CHARGED TO PARENT
    grand_total = school_total + other_fees_total + paystack_fee

    # Get payment type from metadata if available
    payment_type = None
    if hasattr(batch, 'payment_metadata') and batch.payment_metadata:
        payment_type = batch.payment_metadata.get('payment_type')
    
    # If no session/term on batch, try to get from first payment
    if not batch.session and payments.exists():
        first_payment = payments.first()
        if first_payment.session:
            batch.session = first_payment.session
        if first_payment.term:
            batch.term = first_payment.term

    return render(request, "src/receipt.html", {
        "batch": batch,
        "payments": payments,
        "school": school,
        "total_waiver": total_waiver,
        "school_total": school_total,
        "other_fees_total": other_fees_total,
        "paystack_fee": paystack_fee,
        "grand_total": grand_total,
        "payment_method": payment_method,
        "payment_type": payment_type,
    })


def feecomponent_list(request):
    components = FeeComponent.objects.select_related("fee_structure")

    return render(request, "src/feecomponent_list.html", {
        "components": components,
    })


def feecomponent_create(request):
    feestructures = FeeStructure.objects.all()

    if request.method == "POST":
        fee_structure_id = request.POST.get("fee_structure")
        name = request.POST.get("name")
        amount = request.POST.get("amount")

        if not all([fee_structure_id, name, amount]):
            messages.error(request, "All fields are required.")
            return redirect("feecomponent_create")

        FeeComponent.objects.create(
            fee_structure_id=fee_structure_id,
            name=name,
            amount=Decimal(amount)
        )

        messages.success(request, "Fee component added successfully.")
        return redirect("feecomponent_list")

    return render(request, "src/feecomponent_form.html", {
        "feestructures": feestructures,
    })



def feecomponent_update(request, pk):
    component = get_object_or_404(FeeComponent, pk=pk)
    feestructures = FeeStructure.objects.all()

    if request.method == "POST":
        component.fee_structure_id = request.POST.get("fee_structure")
        component.name = request.POST.get("name")
        component.amount = Decimal(request.POST.get("amount"))
        component.save()

        messages.success(request, "Fee component updated successfully.")
        return redirect("feecomponent_list")

    return render(request, "src/feecomponent_form.html", {
        "component": component,
        "feestructures": feestructures,
    })


def feecomponent_delete(request, pk):
    component = get_object_or_404(FeeComponent, pk=pk)
    component.delete()
    messages.success(request, "Fee component deleted successfully.")
    return redirect("feecomponent_list")



def approval_list(request):
    approvals = PartPaymentApproval.objects.select_related("session", "term", "approved_by")

    return render(request, "src/approval_list.html", {
        "approvals": approvals,
    })



def approval_create(request):
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == "POST":
        PartPaymentApproval.objects.create(
            parent_email=request.POST.get("parent_email"),
            session_id=request.POST.get("session"),
            term_id=request.POST.get("term"),
            approved_amount=Decimal(request.POST.get("approved_amount")),
            approved_by=request.user,
        )

        messages.success(request, "Part payment approval created.")
        return redirect("approval_list")

    return render(request, "src/approval_form.html", {
        "sessions": sessions,
        "terms": terms,
    })


def approval_update(request, pk):
    approval = get_object_or_404(PartPaymentApproval, pk=pk)
    sessions = Session.objects.all()
    terms = Term.objects.all()

    if request.method == "POST":
        approval.parent_email = request.POST.get("parent_email")
        approval.session_id = request.POST.get("session")
        approval.term_id = request.POST.get("term")
        approval.approved_amount = Decimal(request.POST.get("approved_amount"))
        approval.status = request.POST.get("status")
        approval.save()

        messages.success(request, "Approval updated.")
        return redirect("approval_list")

    return render(request, "src/approval_form.html", {
        "approval": approval,
        "sessions": sessions,
        "terms": terms,
    })


def approval_delete(request, pk):
    approval = get_object_or_404(PartPaymentApproval, pk=pk)
    approval.delete()
    messages.success(request, "Approval deleted.")
    return redirect("approval_list")




@login_required
def waiver_list(request):
    waivers = FeeWaiverApproval.objects.select_related(
        "student", "session", "term"
    ).order_by("-created_at")

    return render(request, "src/waiver_list.html", {
        "waivers": waivers
    })

@login_required
def waiver_create(request):
    if request.method == "POST":
        student_id = request.POST.get("student")
        session_id = request.POST.get("session")
        term_id = request.POST.get("term")
        percentage = request.POST.get("waiver_percentage")

        FeeWaiverApproval.objects.create(
            student=get_object_or_404(Student, id=student_id),
            session=get_object_or_404(Session, id=session_id),
            term=get_object_or_404(Term, id=term_id),
            waiver_percentage=percentage,
            approved_by=request.user
        )

        return redirect("waiver_list")

    return render(request, "src/waiver_form.html", {
        "students": Student.objects.all(),
        "sessions": Session.objects.all(),
        "terms": Term.objects.all(),
        "percentages": [25, 50, 75, 100],
    })


@login_required
def waiver_update(request, pk):
    waiver = get_object_or_404(FeeWaiverApproval, pk=pk)

    if request.method == "POST":
        waiver.student = get_object_or_404(Student, id=request.POST.get("student"))
        waiver.session = get_object_or_404(Session, id=request.POST.get("session"))
        waiver.term = get_object_or_404(Term, id=request.POST.get("term"))
        waiver.waiver_percentage = request.POST.get("waiver_percentage")
        waiver.status = request.POST.get("status")
        waiver.save()

        return redirect("waiver_list")

    return render(request, "src/waiver_form.html", {
        "waiver": waiver,
        "students": Student.objects.all(),
        "sessions": Session.objects.all(),
        "terms": Term.objects.all(),
        "percentages": [25, 50, 75, 100],
        "statuses": ["active", "used", "expired"],
    })


@login_required
def waiver_delete(request, pk):
    waiver = get_object_or_404(FeeWaiverApproval, pk=pk)

    if request.method == "POST":
        waiver.delete()
        return redirect("waiver_list")

    return render(request, "src/confirm_delete.html", {
        "object": waiver
    })


from decimal import Decimal
from django.db.models import Sum
from src.models import Payment


def compute_student_fee_status(student, fee_structure, session, term):
    """
    Single source of truth for student fee computation
    """

    total_paid = Payment.objects.filter(
        student=student,
        session=session,
        term=term,
        payment_method__in=["cash", "bank_transfer", "credit_card", "wallet"]
    ).aggregate(total=Sum("amount_paid"))["total"] or Decimal("0.00")

    total_waiver = Payment.objects.filter(
        student=student,
        session=session,
        term=term,
        payment_method="waiver"
    ).aggregate(total=Sum("amount_paid"))["total"] or Decimal("0.00")

    expected = fee_structure.total_amount
    outstanding = expected - (total_paid + total_waiver)

    if outstanding <= 0:
        status = "PAID"
    elif total_paid > 0 or total_waiver > 0:
        status = "PARTIAL"
    else:
        status = "NOT PAID"

    return {
        "expected": expected,
        "paid": total_paid,
        "waiver": total_waiver,
        "outstanding": max(outstanding, Decimal("0.00")),
        "status": status,
    }




@login_required(login_url="login")
def student_payment_status_report(request):
    sessions = Session.objects.all()
    classes = SchoolClass.objects.all()

    results = []

    session_id = request.GET.get("session")
    term_id = request.GET.get("term")
    class_id = request.GET.get("school_class")

    # Terms are scoped to the selected session - see class_fee_compliance for
    # why (sessions share term names, so an unfiltered list makes it easy to
    # pick the wrong session's term).
    terms = Term.objects.filter(session_id=session_id).order_by("id") if session_id else Term.objects.none()

    if session_id and term_id and class_id:
        session = Session.objects.get(id=session_id)
        term = Term.objects.get(id=term_id)
        school_class = SchoolClass.objects.get(id=class_id)

        students = Student.objects.filter(enrolled_class=school_class)

        for student in students:
            fee = FeeStructure.objects.filter(
                section=student.enrolled_class.section,
                session=session,
                term_group=term.name.lower().split()[0],
                student_type="new" if student.admission_status == "admitted" else "returning",
            ).first()

            if not fee:
                continue

            data = compute_student_fee_status(student, fee, session, term)

            results.append({
                "student": student,
                "class": school_class,
                "term": term,
                "session": session,
                **data,
            })

    return render(request, "src/student_payment_status.html", {
        "sessions": sessions,
        "terms": terms,
        "classes": classes,
        "results": results,
        "selected_session": session_id,
        "selected_term": term_id,
        "selected_class": class_id,
    })



from decimal import Decimal
from django.db.models import Sum
from django.shortcuts import render
from django.contrib.auth.decorators import login_required

@login_required(login_url="login")
def class_fee_compliance(request):
    """
    Simple payment record for a session/term: did each student pay, and if
    so what/when - not a balance/compliance calculator. Previously this
    computed an expected amount from FeeStructure and showed waived/
    outstanding/compliance % per student; all of that is gone by design (see
    fee_type below for why "expected" doesn't apply once Tahfeez is in the
    picture - it's opt-in rather than assigned by class the way school fees are).
    """
    from wallet.services.fee_service import is_tahfeez_fee, is_tahfeez_transportation_fee

    classes = SchoolClass.objects.all()
    sessions = Session.objects.all()

    results = []

    class_id = request.GET.get("class")
    session_id = request.GET.get("session")
    term_id = request.GET.get("term")

    fee_type = request.GET.get("fee_type", "school")
    if fee_type not in ("school", "tahfeez"):
        fee_type = "school"

    # Terms are scoped to the selected session - sessions share term names
    # ("First Term" exists once per session), so listing every Term
    # unfiltered let staff pick the wrong session's term by mistake.
    terms = Term.objects.filter(session_id=session_id).order_by("id") if session_id else Term.objects.none()
    paid_status = request.GET.get("paid_status")  # "", "paid", "not_paid"
    export_excel = request.GET.get("export_excel") == "true"  # Export flag

    selected_class_name = None

    # Only require session and term to be selected
    if session_id and term_id:
        session = Session.objects.get(id=session_id)
        term = Term.objects.get(id=term_id)

        # Get students based on class selection
        if class_id:
            school_class = SchoolClass.objects.get(id=class_id)
            base_students = Student.objects.filter(enrolled_class=school_class)
            selected_class_name = str(school_class)
        else:
            base_students = Student.objects.filter(enrolled_class__isnull=False)
            selected_class_name = "All Classes"

        base_students = base_students.select_related("enrolled_class")

        # "Paid" always means fee_type's specific fee(s) for this exact
        # session/term - never an aggregate/expected-balance calculation.
        if fee_type == "tahfeez":
            term_other_fees = OtherFeeStructure.objects.filter(session=session, term=term)
            core_fee_ids = {f.id for f in term_other_fees if is_tahfeez_fee(f) and not is_tahfeez_transportation_fee(f)}
            transport_fee_ids = {f.id for f in term_other_fees if is_tahfeez_transportation_fee(f)}
            payments_qs = Payment.objects.filter(
                session=session, term=term, status="paid",
                other_fee_id__in=core_fee_ids | transport_fee_ids,
            ).select_related("student", "other_fee")
        else:
            payments_qs = Payment.objects.filter(
                session=session, term=term, status="paid", fee_structure__isnull=False,
            ).select_related("student")

        payments_by_student = {}
        for p in payments_qs:
            payments_by_student.setdefault(p.student_id, []).append(p)

        # Inactive students are left out by default (no longer enrolled, so
        # their absence here isn't "junk" to clean up) - unless they actually
        # paid something for this exact session/term/fee_type, in which case
        # that payment still belongs on the record.
        included_students = list(base_students.filter(status="active"))
        for student in base_students.exclude(status="active"):
            if student.id in payments_by_student:
                included_students.append(student)

        for student in included_students:
            student_payments = payments_by_student.get(student.id, [])

            if fee_type == "tahfeez":
                paid_overall = any(p.other_fee_id in core_fee_ids for p in student_payments)
            else:
                paid_overall = bool(student_payments)

            if paid_status == "paid" and not paid_overall:
                continue
            if paid_status == "not_paid" and paid_overall:
                continue

            class_name = str(student.enrolled_class) if student.enrolled_class else "Not assigned"

            if not student_payments:
                results.append({
                    "student": student, "class_name": class_name,
                    "fee_label": "Tahfeez" if fee_type == "tahfeez" else "School Fees",
                    "paid": False, "amount": None, "date_paid": None,
                })
            else:
                for p in student_payments:
                    results.append({
                        "student": student, "class_name": class_name,
                        "fee_label": p.other_fee.name if fee_type == "tahfeez" else "School Fees",
                        "paid": True, "amount": p.amount_paid, "date_paid": p.payment_date,
                    })

        results.sort(key=lambda r: (r["class_name"], str(r["student"]), r["date_paid"] or datetime.min.date()))

    # ======================================================
    # EXPORT TO EXCEL
    # ======================================================
    if export_excel and results:
        session = Session.objects.get(id=session_id) if session_id else None
        term = Term.objects.get(id=term_id) if term_id else None
        return export_compliance_to_excel(results, session, term, selected_class_name, request)

    # Just counts, plus the one total the report is actually for - no
    # expected/waived/outstanding calculation.
    summary = {
        "total_rows": len(results),
        "paid": len([r for r in results if r["paid"]]),
        "not_paid": len([r for r in results if not r["paid"]]),
        "total_amount": sum((r["amount"] for r in results if r["amount"] is not None), Decimal("0.00")),
    }

    # Group results by class for display if "All Classes" is selected. Each
    # group carries its own subtotal alongside the rows, rather than a
    # separate dict keyed by class name, since Django templates can't index
    # a dict by a loop variable without a custom filter.
    results_by_class = {}
    if not class_id and results:
        for result in results:
            group = results_by_class.setdefault(result["class_name"], {"rows": [], "total": Decimal("0.00")})
            group["rows"].append(result)
            if result["amount"] is not None:
                group["total"] += result["amount"]

    return render(request, "src/class_fee_compliance.html", {
        "classes": classes,
        "sessions": sessions,
        "terms": terms,
        "results": results,
        "results_by_class": results_by_class,
        "summary": summary,
        "selected_class": class_id,
        "selected_session": session_id,
        "selected_term": term_id,
        "selected_fee_type": fee_type,
        "selected_paid_status": paid_status,
        "selected_class_name": selected_class_name if session_id and term_id else None,
        "selected_session_name": session.name if session_id and term_id else None,
        "selected_term_name": term.name if session_id and term_id else None,
    })

def export_compliance_to_excel(results, session, term, class_name, request):
    """
    Export the fee compliance record (one row per payment, or one "Not
    Paid" row per student with nothing to show) to Excel.
    """
    import pandas as pd
    from django.http import HttpResponse
    from io import BytesIO
    from datetime import datetime
    
    data = []
    for row in results:
        data.append({
            'Student Name': str(row["student"]),
            'Admission Number': row["student"].admission_number or '',
            'Class': row["class_name"],
            'Session': session.name if session else '',
            'Term': term.name if term else '',
            'Fee': row["fee_label"],
            'Paid': 'Yes' if row["paid"] else 'No',
            'Amount': float(row["amount"]) if row["amount"] is not None else '',
            'Date Paid': row["date_paid"].strftime('%Y-%m-%d') if row["date_paid"] else '',
        })

    # Create DataFrame
    df = pd.DataFrame(data)
    
    # Create Excel file
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Fee Compliance Report', index=False)
        
        # Auto-adjust column widths
        worksheet = writer.sheets['Fee Compliance Report']
        for column in worksheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            worksheet.column_dimensions[column_letter].width = adjusted_width
        
        # Add some styling to header row
        from openpyxl.styles import Font, PatternFill
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        
        for cell in worksheet[1]:
            cell.font = header_font
            cell.fill = header_fill
    
    output.seek(0)
    
    # Create HTTP response
    filename = f"fee_compliance_{class_name}_{session.name if session else ''}_{term.name if term else ''}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    filename = filename.replace(" ", "_")
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response



# def public_payment(request):
#     sessions = Session.objects.all()

#     if request.method == "POST":
#         email = request.POST.get("email")
#         student_numbers = request.POST.get("students").split(",")
#         session_id = request.POST.get("session")

#         term_group = request.POST.get("term_group")          # radio
#         student_type = request.POST.get("student_type")      # radio
#         transport = request.POST.get("transport") == "on"    # checkbox

#         session = Session.objects.get(id=session_id)
#         students = Student.objects.filter(admission_number__in=student_numbers)

#         breakdown = []
#         grand_total = Decimal("0.00")

#         for student in students:
#             fee = FeeStructure.objects.filter(
#                 section=student.enrolled_class.section,
#                 session=session,
#                 term_group=term_group,
#                 student_type=student_type,
#                 transport=transport,
#             ).first()

#             if not fee:
#                 messages.error(
#                     request,
#                     f"No fee structure found for {student} "
#                     f"({student.enrolled_class.section})"
#                 )
#                 return redirect("public_payment")

#             total_paid = Payment.objects.filter(
#                 student=student,
#                 fee_structure=fee,
#                 session=session,
#             ).aggregate(total=Sum("amount_paid"))["total"] or Decimal("0.00")

#             balance = fee.total_amount - total_paid
#             grand_total += balance

#             breakdown.append({
#                 "student": student,
#                 "fee": fee.total_amount,
#                 "paid": total_paid,
#                 "balance": balance,
#             })

#         request.session["payment_data"] = {
#             "email": email,
#             "session": session.id,
#             "students": student_numbers,
#             "term_group": term_group,
#             "student_type": student_type,
#             "transport": transport,
#         }

#         return render(request, "src/payment_breakdown.html", {
#             "breakdown": breakdown,
#             "grand_total": grand_total,
#         })

#     return render(request, "src/public_payment.html", {
#         "sessions": sessions,
#     })


# def initialize_paystack(request):
#     amount = Decimal(request.POST.get("amount"))
#     data = request.session["payment_data"]

#     reference = uuid.uuid4().hex[:8].upper()

#     batch = PaymentBatch.objects.create(
#         reference=reference,
#         parent_email=data["email"],
#         amount_paid=amount,
#         session_id=data["session"],
#     )

#     response = requests.post(
#         "https://api.paystack.co/transaction/initialize",
#         headers={
#             "Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}",
#             "Content-Type": "application/json"
#         },
#         json={
#             "email": data["email"],
#             "amount": int(amount * 100),
#             "reference": reference,
#             "callback_url": request.build_absolute_uri("/school/pay/callback/")
#         }
#     )

#     return redirect(response.json()["data"]["authorization_url"])


# def paystack_callback(request):
#     reference = request.GET.get("reference")

#     response = requests.get(
#         f"https://api.paystack.co/transaction/verify/{reference}",
#         headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"}
#     )

#     data = response.json()["data"]

#     if data["status"] != "success":
#         return render(request, "payments/failed.html")

#     batch = PaymentBatch.objects.get(reference=reference)
#     batch.status = "success"
#     batch.save()

#     payment_data = request.session["payment_data"]
#     students = Student.objects.filter(
#         admission_number__in=payment_data["students"]
#     )

#     amount_left = batch.amount_paid

#     for student in students:
#         fee = FeeStructure.objects.filter(
#             section=student.enrolled_class.section,
#             session=batch.session,
#             term_group=payment_data["term_group"],
#             student_type=payment_data["student_type"],
#             transport=payment_data["transport"],
#         ).first()

#         paid_so_far = Payment.objects.filter(
#             student=student,
#             fee_structure=fee,
#             session=batch.session,
#         ).aggregate(total=Sum("amount_paid"))["total"] or Decimal("0.00")

#         balance = fee.total_amount - paid_so_far

#         if amount_left <= 0:
#             break

#         pay_amount = min(balance, amount_left)

#         Payment.objects.create(
#             student=student,
#             fee_structure=fee,
#             amount_paid=pay_amount,
#             payment_method="credit_card",
#             status="paid",
#             session=batch.session,
#             payment_batch=batch,
#         )

#         amount_left -= pay_amount

#     return render(request, "src/success.html", {
#         "reference": reference
#     })



# def parent_dashboard(request):
#     payments = None

#     if request.method == "POST":
#         email = request.POST.get("email")

#         payments = Payment.objects.filter(
#             payment_batch__parent_email=email
#         ).select_related("student", "fee_structure")

#     return render(request, "src/parent_dashboard.html", {
#         "payments": payments
#     })


# def payment_receipt(request, reference):
#     batch = get_object_or_404(PaymentBatch, reference=reference)

#     payments = Payment.objects.filter(
#         payment_batch=batch
#     ).select_related("student")

#     school = SchoolConfig.objects.first()

#     return render(request, "src/receipt.html", {
#         "batch": batch,
#         "payments": payments,
#         "data2": school
#     })


# Add these imports if not already present
import json
import hmac
import hashlib
from decimal import Decimal
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.core.paginator import Paginator

# ============================================
# NEW UNIFIED PAYMENT VIEWS
# ============================================


def unified_payment(request):
    """Unified payment entry point for school fees, Tahfeez fees, and other fees"""
    from website.models import Picture
    from wallet.services.fee_service import split_special_other_fees

    if not settings.UNIFIED_PAYMENT_ENABLED:
        messages.error(request, 'Direct online payment is temporarily unavailable. Please use the parent wallet portal instead.')
        return redirect('home')

    # Tahfeez is just OtherFeeStructure rows, split out here so it gets its
    # own tab instead of sitting in the general Other Fees list.
    # transportation_fees is always empty now - transportation fees (now
    # billed per class) are regular Other Fees, see fee_service.is_transportation_fee.
    tahfeez_fees, transportation_fees, other_fees = split_special_other_fees(
        OtherFeeStructure.objects.filter(active=True)
    )

    context = {
        'sessions': Session.objects.filter(current=True),
        'other_fees': other_fees,
        'tahfeez_fees': tahfeez_fees,
        'transportation_fees': transportation_fees,
        'payment_types': [
            {'value': 'school_fees', 'label': 'School Fees (Tuition & Mandatory Fees)'},
            {'value': 'tahfeez_fees', 'label': 'Tahfeez Fees'},
            {'value': 'other_fees', 'label': 'Other Fees (Uniform, Transport, etc.)'}
        ],
        'student_types': [
            {'value': 'returning', 'label': 'Returning Student'},
            {'value': 'new', 'label': 'New Intake'}
        ],
        'transport_options': [
            {'value': 'false', 'label': 'No Transport'},
            {'value': 'true', 'label': 'With Transport'}
        ],
        'data': Picture.objects.first(),
    }
    
    return render(request, 'src/unified_payment.html', context)


@require_http_methods(["GET"])
def get_session_terms(request):
    """API endpoint to get terms for a specific session"""
    session_id = request.GET.get('session_id')
    
    if not session_id:
        return JsonResponse({'error': 'Session ID required'}, status=400)
    
    try:
        session = Session.objects.get(id=session_id)
        terms = Term.objects.filter(session=session).values('id', 'name')
        
        term_mapping = []
        for term in terms:
            term_group = term['name'].split()[0].lower()
            term_mapping.append({
                'id': term['id'],
                'name': term['name'],
                'term_group': term_group
            })
        
        return JsonResponse({'terms': term_mapping}, status=200)
    
    except Session.DoesNotExist:
        return JsonResponse({'error': 'Session not found'}, status=404)


@require_http_methods(["POST"])
def get_student_details(request):
    """API to validate student admission numbers"""
    data = json.loads(request.body)
    admission_numbers = data.get('admission_numbers', [])
    
    students = Student.objects.filter(admission_number__in=admission_numbers)
    
    results = []
    for student in students:
        results.append({
            'id': student.id,
            'admission_number': student.admission_number,
            'name': f"{student.first_name} {student.last_name}",
            'class': str(student.enrolled_class) if student.enrolled_class else 'Not Assigned',
            'status': student.admission_status,
        })
    
    return JsonResponse({
        'found': len(results),
        'total_requested': len(admission_numbers),
        'students': results,
        'not_found': [num for num in admission_numbers if num not in [s['admission_number'] for s in results]]
    }, status=200)


@require_http_methods(["POST"])
def calculate_fees_api(request):
    """API to calculate fees based on selection"""
    data = json.loads(request.body)
    
    fee_type = data.get('fee_type', 'school_fees')

    if fee_type == 'school_fees':
        return calculate_school_fees_api(data)
    elif fee_type == 'tahfeez_fees':
        return calculate_tahfeez_fees_api(data)
    else:
        return calculate_other_fees_api(data)


def calculate_school_fees_api(data):
    """Calculate school fees with waivers and previous payments"""
    from wallet.services.fee_service import calculate_school_fee_outstanding

    session_id = data.get('session_id')
    term_group = data.get('term_group')
    student_type = data.get('student_type', 'returning')
    transport = data.get('transport', False)
    admission_numbers = data.get('admission_numbers', [])
    
    if not admission_numbers:
        return JsonResponse({'error': 'No admission numbers provided'}, status=400)
    
    try:
        session = Session.objects.get(id=session_id)
        
        # Find term by term_group
        term = None
        for t in Term.objects.filter(session=session):
            if t.name.lower().startswith(term_group):
                term = t
                break
        
        if not term:
            return JsonResponse({'error': 'Term not found for this session'}, status=404)
        
        students = Student.objects.filter(admission_number__in=admission_numbers)
        
        if students.count() != len(admission_numbers):
            found_numbers = [s.admission_number for s in students]
            not_found = [num for num in admission_numbers if num not in found_numbers]
            return JsonResponse({'error': f'Students not found: {", ".join(not_found)}'}, status=404)
        
        breakdown = []
        grand_total = Decimal('0.00')
        
        for student in students:
            if not student.enrolled_class or not student.enrolled_class.section:
                return JsonResponse({'error': f'Student {student.admission_number} has no class/section assigned'}, status=400)

            result = calculate_school_fee_outstanding(
                student, session, term, term_group, student_type, transport
            )

            if not result:
                return JsonResponse({
                    'error': f'No fee structure found for {student.first_name} {student.last_name} (Section: {student.enrolled_class.section}, Term: {term_group})'
                }, status=404)

            grand_total += result['balance']

            breakdown.append({
                'student_id': student.id,
                'admission_number': student.admission_number,
                'name': f"{student.first_name} {student.last_name}",
                'class': str(student.enrolled_class),
                'total_fee': float(result['total_fee']),
                'paid': float(result['paid']),
                'waiver_percentage': result['waiver_percentage'],
                'waived_amount': float(result['waived_amount']),
                'balance': float(result['balance']),
                'fee_structure_id': result['fee_structure'].id,
                'fee_structure_total': float(result['total_fee']),
            })
        
        return JsonResponse({
            'success': True,
            'breakdown': breakdown,
            'grand_total': float(grand_total),
            'session_name': session.name,
            'session_id': session.id,
            'term_name': term.name,
            'term_id': term.id,
            'term_group': term_group,
        }, status=200)
        
    except Session.DoesNotExist:
        return JsonResponse({'error': 'Session not found'}, status=404)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'error': str(e)}, status=500)



def calculate_other_fees_api(data):
    """Calculate other fees with session and term"""
    from wallet.services.fee_service import calculate_other_fee_outstanding

    import traceback
    from decimal import Decimal
    
    print("=" * 50)
    print("calculate_other_fees_api called")
    
    admission_numbers = data.get('admission_numbers', [])
    fee_ids = data.get('fee_ids', [])
    session_id = data.get('session_id')
    term_id = data.get('term_id')
    email = data.get('email', '')
    
    print(f"Session ID: {session_id}")
    print(f"Term ID: {term_id}")
    print(f"Admission numbers: {admission_numbers}")
    print(f"Fee IDs: {fee_ids}")
    
    # Validate
    if not admission_numbers:
        return JsonResponse({'error': 'No admission numbers provided'}, status=400)
    
    if not fee_ids:
        return JsonResponse({'error': 'No fees selected'}, status=400)
    
    if not session_id:
        return JsonResponse({'error': 'Session is required'}, status=400)
    
    if not term_id:
        return JsonResponse({'error': 'Term is required'}, status=400)
    
    try:
        # Get session and term
        session = Session.objects.get(id=session_id)
        term = Term.objects.get(id=term_id)
        
        # Clean admission numbers
        if isinstance(admission_numbers, str):
            admission_numbers = [num.strip() for num in admission_numbers.split(',') if num.strip()]
        else:
            admission_numbers = [str(num).strip() for num in admission_numbers if str(num).strip()]
        
        # Get students
        students = Student.objects.filter(admission_number__in=admission_numbers)
        
        if students.count() == 0:
            return JsonResponse({'error': f'No students found with admission numbers: {admission_numbers}'}, status=404)
        
        # Get other fees
        other_fees = OtherFeeStructure.objects.filter(id__in=fee_ids, active=True)

        if other_fees.count() == 0:
            return JsonResponse({'error': f'No active fees found with IDs: {fee_ids}'}, status=404)

        # Build breakdown - each fee's price can depend on how many of the
        # selected students have already been charged it (multi_child_discount_percent),
        # so totals are accumulated from the actual per-student amounts rather
        # than a flat per-student figure multiplied by student count.
        child_index_by_fee = {}
        breakdown = []
        grand_total = Decimal('0')
        for student in students:
            student_fees = []
            student_total = Decimal('0')
            for fee in other_fees:
                child_index = child_index_by_fee.get(fee.id, 0)
                child_index_by_fee[fee.id] = child_index + 1
                result = calculate_other_fee_outstanding(student, fee, session, term, child_index)
                student_fees.append({
                    'id': result['fee_id'],
                    'name': result['name'],
                    'amount': float(result['amount'])
                })
                student_total += result['amount']

            grand_total += student_total
            breakdown.append({
                'student_id': student.id,
                'admission_number': student.admission_number,
                'name': f"{student.first_name} {student.last_name}",
                'class': str(student.enrolled_class) if student.enrolled_class else 'Not Assigned',
                'fees': student_fees,
                'total': float(student_total),
            })
        
        response_data = {
            'success': True,
            'breakdown': breakdown,
            'grand_total': float(grand_total),
            'session_id': session.id,
            'session_name': session.name,
            'term_id': term.id,
            'term_name': term.name,
            'other_fees': [{'id': fee.id, 'name': fee.name, 'amount': float(fee.amount)} for fee in other_fees],
        }
        
        return JsonResponse(response_data, status=200)
        
    except Session.DoesNotExist:
        return JsonResponse({'error': 'Session not found'}, status=404)
    except Term.DoesNotExist:
        return JsonResponse({'error': 'Term not found'}, status=404)
    except Exception as e:
        print(f"Exception: {str(e)}")
        traceback.print_exc()
        return JsonResponse({'error': str(e)}, status=500)


def calculate_tahfeez_fees_api(data):
    """
    Calculate Tahfeez fees for a session/term. Unlike calculate_other_fees_api,
    the payer never picks fee_ids by checkbox here - every active Tahfeez fee
    for the session/term is resolved automatically, plus every active
    Transportation fee when the payer opts in via the transport toggle. Once
    resolved, the rest of the calculation (breakdown, discounts, totals) is
    identical to Other Fees, so it's delegated to calculate_other_fees_api.
    """
    from wallet.services.fee_service import resolve_tahfeez_fee_ids

    session_id = data.get('session_id')
    term_id = data.get('term_id')

    if not session_id:
        return JsonResponse({'error': 'Session is required'}, status=400)
    if not term_id:
        return JsonResponse({'error': 'Term is required'}, status=400)

    session = Session.objects.filter(id=session_id).first()
    term = Term.objects.filter(id=term_id).first()
    if not session:
        return JsonResponse({'error': 'Session not found'}, status=404)
    if not term:
        return JsonResponse({'error': 'Term not found'}, status=404)

    transport = bool(data.get('transport'))
    fee_ids = resolve_tahfeez_fee_ids(session, term, transport)
    if not fee_ids:
        return JsonResponse({'error': 'No active Tahfeez fee found for this session/term'}, status=404)

    return calculate_other_fees_api({**data, 'fee_ids': fee_ids})


@require_http_methods(["POST"])
def initialize_paystack_unified(request):
    """Initialize Paystack transaction with COMPLETE student information in metadata"""

    import json
    import traceback
    from decimal import Decimal
    from django.http import JsonResponse

    if not settings.UNIFIED_PAYMENT_ENABLED:
        return JsonResponse({'error': 'Direct online payment is temporarily unavailable. Please use the parent wallet portal instead.'}, status=503)

    try:
        payment_data_str = request.POST.get('payment_data', '{}')
        
        if not payment_data_str or payment_data_str == '{}':
            return JsonResponse({'error': 'No payment data received'}, status=400)
        
        payment_data = json.loads(payment_data_str)
        
        payment_method = payment_data.get('payment_method')
        amount = Decimal(str(payment_data.get('amount', 0)))
        email = payment_data.get('email')
        fee_type = payment_data.get('fee_type')
        
        # Get session and term
        session_id = payment_data.get('session_id')
        term_id = payment_data.get('term_id')
        
        if not all([payment_method, amount, email]):
            return JsonResponse({'error': 'Missing required fields'}, status=400)
        
        if not session_id:
            return JsonResponse({'error': 'Session is required'}, status=400)
        
        if not term_id:
            return JsonResponse({'error': 'Term is required'}, status=400)
        
        if amount <= 0:
            return JsonResponse({'error': 'Invalid payment amount'}, status=400)
        
        # Get session and term objects
        try:
            session = Session.objects.get(id=session_id)
            term = Term.objects.get(id=term_id)
        except Session.DoesNotExist:
            return JsonResponse({'error': 'Session not found'}, status=404)
        except Term.DoesNotExist:
            return JsonResponse({'error': 'Term not found'}, status=404)
        
        # Create batch reference
        import uuid
        reference = f"GIIA-{uuid.uuid4().hex[:8].upper()}"
        
        # Determine channels based on payment method
        if payment_method == "card":
            channels = ["card"]
        else:
            channels = ["bank_transfer", "ussd"]
        
        # ============================================================
        # BUILD COMPLETE STUDENT INFORMATION FOR METADATA
        # ============================================================
        students_info = []
        breakdown = payment_data.get('breakdown', [])
        
        for item in breakdown:
            student_info = {
                'student_id': item.get('student_id'),
                'admission_number': item.get('admission_number'),
                'name': item.get('name'),
                'class': item.get('class'),
                'amount': item.get('balance', item.get('total', 0)),
            }
            
            # Add fee structure info if available
            if fee_type == 'school_fees':
                student_info['fee_structure_id'] = item.get('fee_structure_id')
                student_info['total_fee'] = item.get('total_fee')
                student_info['paid_before'] = item.get('paid')
                student_info['waiver_percentage'] = item.get('waiver_percentage')
                student_info['waived_amount'] = item.get('waived_amount')
            else:
                # For other fees, include the fee items
                student_info['fees'] = item.get('fees', [])
            
            students_info.append(student_info)
        
        # Create custom fields for Paystack dashboard
        custom_fields = [
            {"display_name": "Payment Type", "variable_name": "payment_type", "value": fee_type},
            {"display_name": "Session", "variable_name": "session", "value": session.name},
            {"display_name": "Term", "variable_name": "term", "value": term.name},
            {"display_name": "Students", "variable_name": "students", "value": str(len(students_info))},
        ]
        
        # Add each student as a custom field (limited to 5, but better than nothing)
        for idx, student in enumerate(students_info[:5]):
            custom_fields.append({
                "display_name": f"Student {idx+1}",
                "variable_name": f"student_{idx+1}",
                "value": f"{student['admission_number']} - {student['name']} - ₦{student['amount']}"
            })
        
        # Store COMPLETE metadata in the transaction
        metadata = {
            "custom_fields": custom_fields,
            "payment_data": {
                'fee_type': fee_type,
                'session_id': session.id,
                'session_name': session.name,
                'term_id': term.id,
                'term_name': term.name,
                'student_count': len(students_info),
                'students': students_info,  # FULL STUDENT DETAILS
                'breakdown': breakdown,     # COMPLETE BREAKDOWN
                'email': email,
                'payment_method': payment_method,
                'amount': str(amount),
                'timestamp': timezone.now().isoformat(),
            }
        }
        
        print(f"Metadata student info: {len(students_info)} students")
        for s in students_info:
            print(f"  - {s['admission_number']}: {s['name']} - ₦{s['amount']}")
        
        # Create payment batch
        batch = PaymentBatch.objects.create(
            reference=reference,
            parent_email=email,
            amount_paid=amount,
            session=session,
            term=term,
            payment_channel=payment_method,
            status="pending",
            payment_metadata={
                'payment_type': fee_type,
                'breakdown': breakdown,
                'students_info': students_info,
                'timestamp': timezone.now().isoformat(),
                'version': '2.0',
            }
        )
        
        # Calculate Paystack fee
        paystack_fee = calculate_paystack_fee(amount, payment_method)
        total_charge = amount + paystack_fee
        
        batch.paystack_fee = paystack_fee
        batch.save()
        
        # Store in session for callback
        request.session['unified_payment_metadata'] = {
            'payment_type': fee_type,
            'breakdown': breakdown,
            'students_info': students_info,
            'batch_id': batch.id,
        }
        request.session['unified_payment_ref'] = reference
        
        # Initialize Paystack transaction with FULL METADATA
        import requests
        response = requests.post(
            "https://api.paystack.co/transaction/initialize",
            headers={
                "Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "email": email,
                "amount": int(total_charge * 100),
                "reference": reference,
                "channels": channels,
                "metadata": metadata,  # Now contains complete student information
                "callback_url": request.build_absolute_uri("/school/pay/callback/"),
            },
        )
        
        res = response.json()
        
        if response.status_code == 200 and res.get("status"):
            return JsonResponse({'redirect_url': res["data"]["authorization_url"]}, status=200)
        
        error_msg = res.get('message', 'Payment initialization failed')
        return JsonResponse({'error': error_msg}, status=400)
        
    except Exception as e:
        print(f"Exception: {str(e)}")
        traceback.print_exc()
        return JsonResponse({'error': str(e)}, status=500)



@csrf_exempt
@require_http_methods(["POST"])
def paystack_webhook(request):
    """Handle Paystack webhook - verifies signature, then delegates to process_paystack_charge_success"""
    import json
    import hmac
    import hashlib

    signature = request.headers.get('x-paystack-signature')
    if not signature:
        return JsonResponse({'error': 'No signature'}, status=400)

    computed_hash = hmac.new(
        settings.PAYSTACK_SECRET_KEY.encode('utf-8'),
        request.body,
        hashlib.sha512
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, signature):
        return JsonResponse({'error': 'Invalid signature'}, status=401)

    try:
        data = json.loads(request.body)
    except ValueError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    if data.get('event') != 'charge.success':
        return JsonResponse({'status': 'ignored'}, status=200)

    try:
        batch = process_paystack_charge_success(data['data'])
    except Exception as e:
        logger.exception('Paystack webhook error for payload %s: %s', data, e)
        return JsonResponse({'error': str(e)}, status=500)

    status = 'success' if batch.status == 'success' else 'no_payments_created'
    return JsonResponse({'status': status}, status=200)