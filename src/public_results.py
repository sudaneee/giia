"""Public "Check Result" page for parents (giia.com.ng/check-result).

A parent picks session, term and result type, types the child's reg no, and
sees the result with a Download PDF button. No login or token: the school
chose reg-no-only access (2026-12-17).

The class is never asked for: it is taken from the class recorded on the
child's results for that session/term (so a promoted child can still see last
term's result). For "End of Term", Kindergarten/Reception children who have
EYFS assessments get the EYFS report sheet automatically; everyone else gets
the normal CA/Exam report sheet.
"""
from collections import namedtuple

from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache

from website.models import Picture

from .models import (
    EYFSAssessment, EYFSReportComment, MidTermResult, Result, SchoolClass,
    SchoolConfig, Session, Student, StudentBehaviouralAssessment,
    TahfeezResult, Term,
)

RESULT_TYPES = [
    ('term', 'End of Term'),
    ('midterm', 'Mid-Term'),
    ('tahfeez', 'Tahfeez'),
]
RESULT_TYPE_LABELS = dict(RESULT_TYPES)

Lookup = namedtuple('Lookup', 'student session term result_type')


# --------------------------------------------------------------------------
# Lookup + validation
# --------------------------------------------------------------------------

def _clean_lookup(params):
    """Validate the 4 inputs. Returns (Lookup, None) or (None, error message)."""
    reg_no = (params.get('reg_no') or '').strip()
    result_type = params.get('type') or ''
    session_id = params.get('session') or ''
    term_id = params.get('term') or ''

    if not (session_id and term_id and reg_no and result_type):
        return None, "Please select the session, term and result type, and enter the student's reg no."
    if result_type not in RESULT_TYPE_LABELS:
        return None, "Please choose a valid result type."

    session = Session.objects.filter(pk=session_id).first() if session_id.isdigit() else None
    term = Term.objects.filter(pk=term_id).first() if term_id.isdigit() else None
    if session is None or term is None:
        return None, "Please choose a valid session and term."
    if term.session_id != session.pk:
        return None, f"{term.name} does not belong to the {session.name} session. Please choose the term again."

    student = Student.objects.filter(admission_number__iexact=reg_no).first()
    if student is None:
        return None, f'No student found with reg no "{reg_no}". Please check the number and try again.'

    return Lookup(student, session, term, result_type), None


def _most_common_class(queryset):
    row = (queryset.values('class_assigned')
           .annotate(n=Count('id')).order_by('-n').first())
    return SchoolClass.objects.filter(pk=row['class_assigned']).first() if row else None


def _resolve_report(lookup):
    """Work out which report sheet applies and the class it belongs to.

    Returns (kind, school_class) where kind is 'eyfs', 'term', 'midterm' or
    'tahfeez', or (None, None) when nothing has been published.
    """
    filters = dict(student=lookup.student, session=lookup.session, term=lookup.term)

    if lookup.result_type == 'term':
        eyfs_class = _most_common_class(EYFSAssessment.objects.filter(**filters))
        if eyfs_class is None:
            eyfs_class = _most_common_class(EYFSReportComment.objects.filter(**filters))
        if eyfs_class is not None:
            return 'eyfs', eyfs_class
        result_class = _most_common_class(Result.objects.filter(**filters))
        return ('term', result_class) if result_class else (None, None)

    model = MidTermResult if lookup.result_type == 'midterm' else TahfeezResult
    school_class = _most_common_class(model.objects.filter(**filters))
    return (lookup.result_type, school_class) if school_class else (None, None)


# --------------------------------------------------------------------------
# Per-report data (mirrors the staff report views in src/views.py)
# --------------------------------------------------------------------------

def _grade_for(average):
    for floor, grade in ((76, 'A+'), (70, 'A'), (65, 'A-'), (60, 'B+'), (55, 'B'),
                         (50, 'B-'), (46, 'C+'), (43, 'C'), (39, 'C-')):
        if average >= floor:
            return grade
    return 'F'


def _comment_for(score, gender):
    if score > 100 or score < 0:
        return "Invalid score."
    if score >= 65:
        eng = "AN EXCELLENT PERFORMANCE, KEEP IT UP."
        ar_m = "فاز بتقدير ممتاز ويرجى له التفوق في الفترات القادمة"
        ar_f = "فازت بتقدير ممتاز ويرجى لها التفوق في الفترات القادمة"
    elif score >= 50:
        eng = "A VERY GOOD RESULT, PUT IN MORE EFFORT."
        ar_m = "فاز بتقدير جيد جدا ويرجى له التقدم في الفترة المقبلة"
        ar_f = "فازت بتقدير جيد جدا ويرجى لها التقدم في الفترة المقبلة"
    elif score >= 39:
        eng = "A GOOD RESULT, TRY HARDER NEXT TERM."
        ar_m = "فاز بتقدير جيد ويرجى له الجهد الكبير في الفترة المقبلة"
        ar_f = "فازت بتقدير جيد ويرجى لها الجهد الكبير في الفترة المقبلة"
    else:
        eng = "A SATISFACTORY RESULT, TRY TO IMPROVE NEXT TERM."
        ar_m = "تقدير ضعيف،يرجى منه التقدم"
        ar_f = "تقدير ضعيف، يرجى منها التقدم"
    return f"{eng}\n{ar_m if gender == 'Male' else ar_f}"


def _term_data(lookup, school_class):
    results = Result.objects.filter(
        session=lookup.session, term=lookup.term, class_assigned=school_class,
        student=lookup.student,
    ).select_related('subject')
    total_score = sum(r.total_marks for r in results)
    count = results.count()
    average = total_score / count if count else 0
    return {
        'student': lookup.student,
        'results': results,
        'total_score': total_score,
        'average_score': average,
        'overall_grade': _grade_for(average),
        'behavioral_assessment': StudentBehaviouralAssessment.objects.filter(
            session=lookup.session, term=lookup.term, school_class=school_class,
            student=lookup.student,
        ).first(),
        'comments': _comment_for(average, lookup.student.gender),
    }


def _tahfeez_data(lookup, school_class):
    results = TahfeezResult.objects.filter(
        session=lookup.session, term=lookup.term, class_assigned=school_class,
        student=lookup.student,
    )
    total = results.aggregate(total=Sum('marks'))['total'] or 0
    first = results.first()
    return {
        'student': lookup.student,
        'results': [{'subject': r.subject, 'marks': r.marks, 'grade': r.grade} for r in results],
        'total_marks': total,
        'average_marks': total / results.count() if results else 0,
        'overall_grade': first.grade if first else '',
        'class_position': first.class_position if first else 'N/A',
        'comments': _comment_for(total, lookup.student.gender),
    }


def _class_size(model, lookup, school_class):
    return (model.objects.filter(session=lookup.session, term=lookup.term, class_assigned=school_class)
            .values('student').distinct().count())


def _report(request, lookup, kind, school_class, for_pdf):
    """Return (template_name, context) for the report sheet."""
    # Imported here: src.views pulls in WeasyPrint and many other heavy modules.
    from .views import _build_eyfs_results_data, _build_midterm_result_data

    school_config = SchoolConfig.objects.last()
    context = {
        'session': lookup.session,
        'term': lookup.term,
        'school_class': school_class,
        'school_config': school_config,
        'public_view': True,
        'for_pdf': for_pdf,
    }

    if kind in ('term', 'eyfs'):
        header = signature = None
        if school_config and school_config.header_image:
            header = (f"file://{school_config.header_image.path}" if for_pdf
                      else request.build_absolute_uri(school_config.header_image.url))
        if school_config and school_config.signature_image:
            signature = (f"file://{school_config.signature_image.path}" if for_pdf
                         else request.build_absolute_uri(school_config.signature_image.url))
        context.update(header_image_url=header, signature_image_url=signature)

    if kind == 'eyfs':
        context['results_data'] = _build_eyfs_results_data(
            lookup.session, lookup.term, school_class, [lookup.student])
        context['total_students'] = _class_size(EYFSAssessment, lookup, school_class)
        return 'src/display_class_eyfs_results.html', context
    if kind == 'term':
        context['results_data'] = [_term_data(lookup, school_class)]
        context['total_students'] = _class_size(Result, lookup, school_class)
        return 'src/display_class_results.html', context
    if kind == 'midterm':
        context['results_data'] = [_build_midterm_result_data(
            lookup.session, lookup.term, school_class, lookup.student)]
        context['water_mark_logo'] = Picture.objects.filter(title='logo').first()
        return 'src/display_midterm_results.html', context
    context['results_data'] = [_tahfeez_data(lookup, school_class)]
    return 'src/display_class_results_tahfeez.html', context


# --------------------------------------------------------------------------
# Views
# --------------------------------------------------------------------------

def _query_for(lookup, result_type):
    return urlencode({
        'session': lookup.session.pk, 'term': lookup.term.pk,
        'type': result_type, 'reg_no': lookup.student.admission_number,
    })


def _available_alternatives(lookup):
    """Other result types published for this child/term, as (label, url) buttons."""
    options = []
    for value, label in RESULT_TYPES:
        if value == lookup.result_type:
            continue
        kind, _ = _resolve_report(lookup._replace(result_type=value))
        if kind:
            name = 'EYFS Report' if kind == 'eyfs' else f'{label} Result'
            options.append((name, f"{reverse('check-result-view')}?{_query_for(lookup, value)}"))
    return options


def _form_context(params=None, error=None, alternatives=None):
    sessions = Session.objects.order_by('-start_date')
    current = sessions.filter(current=True).first()
    params = params or {}
    return {
        'alternatives': alternatives or [],
        'sessions': sessions,
        'terms': Term.objects.select_related('session').order_by('start_date'),
        'result_types': RESULT_TYPES,
        'selected_session': params.get('session') or (str(current.pk) if current else ''),
        'selected_term': params.get('term', ''),
        'selected_type': params.get('type', 'term'),
        'reg_no': params.get('reg_no', ''),
        'error': error,
    }


@never_cache
def check_result(request):
    """The form page."""
    return render(request, 'website/check-result.html', _form_context())


def _lookup_or_form(request):
    """Shared by the view and PDF endpoints. Returns (lookup, kind, class, error_response)."""
    lookup, error = _clean_lookup(request.GET)
    alternatives = []
    if error is None:
        kind, school_class = _resolve_report(lookup)
        if kind is None:
            label = RESULT_TYPE_LABELS[lookup.result_type]
            alternatives = _available_alternatives(lookup)
            error = (f"No {label} result has been published for {lookup.student.first_name} "
                     f"{lookup.student.last_name} for {lookup.term.name}, {lookup.session.name} yet.")
            error += (" These results are available instead:" if alternatives
                      else " Please check back later or contact the school office.")
    if error:
        return None, None, None, render(request, 'website/check-result.html',
                                        _form_context(request.GET, error, alternatives))
    return lookup, kind, school_class, None


@never_cache
def view_result(request):
    lookup, kind, school_class, error_response = _lookup_or_form(request)
    if error_response:
        return error_response

    template, context = _report(request, lookup, kind, school_class, for_pdf=False)
    context['public_pdf_url'] = f"{reverse('check-result-pdf')}?{_query_for(lookup, lookup.result_type)}"
    context['public_back_url'] = reverse('check-result')
    return render(request, template, context)


@never_cache
def download_result_pdf(request):
    lookup, kind, school_class, error_response = _lookup_or_form(request)
    if error_response:
        return error_response

    from weasyprint import HTML

    template, context = _report(request, lookup, kind, school_class, for_pdf=True)
    html = render_to_string(template, context, request=request)
    pdf = HTML(string=html, base_url=request.build_absolute_uri('/')).write_pdf()

    student = lookup.student
    suffix = {'eyfs': 'EYFS', 'term': 'Result', 'midterm': 'MidTerm', 'tahfeez': 'Tahfeez'}[kind]
    filename = f"{student.first_name}_{student.last_name}_{lookup.term.name}_{suffix}.pdf".replace(' ', '_')
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
