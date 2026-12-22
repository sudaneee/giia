"""Fee waiver tools: renew waivers into a new term, and the waiver report.

Background (2026-12-22): staff were editing last term's waiver to point at the
new term instead of creating a new one (it saves re-typing the list), which
overwrote the history. "Renew Waivers" gives them the same convenience while
keeping one FeeWaiverApproval per student per term; editing a waiver can no
longer change its student/session/term (see waiver_update in views.py).

A waiver only discounts the TUITION component of the school fee. The naira
amount isn't stored anywhere, so the report recomputes it from the fee
structure the child actually paid against: tuition x percentage (capped at
the fee total), exactly as checkout does.
"""
from collections import OrderedDict
from decimal import Decimal

import openpyxl
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from openpyxl.styles import Font

from .models import FeeWaiverApproval, Payment, SchoolClass, Session, Term

WAIVER_PERCENTAGES = [choice for choice, _ in FeeWaiverApproval.WAIVER_CHOICES]
WAIVER_STATUSES = [choice for choice, _ in FeeWaiverApproval.STATUS_CHOICES]


def _terms_by_session():
    """[(session, [terms])] newest session first, for <optgroup> selects."""
    groups = OrderedDict()
    for term in Term.objects.select_related('session').order_by('-session__start_date', 'start_date'):
        groups.setdefault(term.session, []).append(term)
    return list(groups.items())


def _term_or_none(term_id):
    return Term.objects.select_related('session').filter(pk=term_id).first() if str(term_id or '').isdigit() else None


def _student_sort_key(waiver):
    cls = waiver.student.enrolled_class
    return (str(cls) if cls else '~', waiver.student.last_name.lower(), waiver.student.first_name.lower())


# --------------------------------------------------------------------------
# Renew waivers
# --------------------------------------------------------------------------

@login_required(login_url='login')
def waiver_renew(request):
    if request.method == 'POST':
        from_term = _term_or_none(request.POST.get('from_term'))
        to_term = _term_or_none(request.POST.get('to_term'))
        back = f"{reverse('waiver_renew')}?{urlencode({'from_term': request.POST.get('from_term', ''), 'to_term': request.POST.get('to_term', '')})}"

        if not from_term or not to_term:
            messages.error(request, "Please choose both the term to renew from and the term to renew to.")
            return redirect(back)
        if from_term.pk == to_term.pk:
            messages.error(request, "The 'Renew to' term must be different from the 'Renew from' term.")
            return redirect(back)

        selected = set(request.POST.getlist('renew'))
        sources = FeeWaiverApproval.objects.filter(term=from_term, pk__in=[s for s in selected if s.isdigit()])
        already = set(FeeWaiverApproval.objects.filter(term=to_term).values_list('student_id', flat=True))

        created = skipped = 0
        with transaction.atomic():
            for source in sources.select_related('student'):
                if source.student_id in already:
                    skipped += 1
                    continue
                try:
                    pct = int(request.POST.get(f'pct_{source.pk}', source.waiver_percentage))
                except (TypeError, ValueError):
                    pct = source.waiver_percentage
                if pct not in WAIVER_PERCENTAGES:
                    pct = source.waiver_percentage
                FeeWaiverApproval.objects.create(
                    student=source.student,
                    session=to_term.session,
                    term=to_term,
                    waiver_percentage=pct,
                    status='active',
                    approved_by=request.user,
                )
                already.add(source.student_id)
                created += 1

        if created:
            note = f" Skipped {skipped} that already had one." if skipped else ""
            messages.success(request, f"Renewed {created} waiver(s) to {to_term.name} {to_term.session.name}.{note}")
        elif skipped:
            messages.info(request, f"Nothing new to renew: the {skipped} selected student(s) already have a waiver for {to_term.name} {to_term.session.name}.")
        else:
            messages.error(request, "No waivers were selected.")
        return redirect(back)

    from_term = _term_or_none(request.GET.get('from_term'))
    to_term = _term_or_none(request.GET.get('to_term'))

    rows = []
    if from_term:
        existing = {}
        if to_term and to_term.pk != from_term.pk:
            existing = {w.student_id: w for w in FeeWaiverApproval.objects.filter(term=to_term)}
        sources = sorted(
            FeeWaiverApproval.objects.filter(term=from_term).select_related('student__enrolled_class'),
            key=_student_sort_key,
        )
        for waiver in sources:
            rows.append({
                'waiver': waiver,
                'existing': existing.get(waiver.student_id),
                'checked': waiver.status != 'expired' and waiver.student_id not in existing,
            })

    return render(request, 'src/waiver_renew.html', {
        'terms_by_session': _terms_by_session(),
        'from_term': from_term,
        'to_term': to_term,
        'same_term': bool(from_term and to_term and from_term.pk == to_term.pk),
        'rows': rows,
        'renewable_count': sum(1 for r in rows if not r['existing']),
        'percentages': WAIVER_PERCENTAGES,
    })


# --------------------------------------------------------------------------
# Waiver report
# --------------------------------------------------------------------------

def _report_filters(params):
    session = Session.objects.filter(pk=params.get('session')).first() if str(params.get('session') or '').isdigit() else None
    term = _term_or_none(params.get('term'))
    if term:
        session = term.session  # a chosen term decides the session
    school_class = (SchoolClass.objects.filter(pk=params.get('class')).first()
                    if str(params.get('class') or '').isdigit() else None)
    status = params.get('status') if params.get('status') in WAIVER_STATUSES else ''
    return session, term, school_class, status


def _waiver_row(waiver):
    """One report row: the waiver plus the tuition/amount from the fee actually paid."""
    payments = Payment.objects.filter(
        student=waiver.student, session=waiver.session, term=waiver.term,
        fee_structure__isnull=False, status='paid',
    ).exclude(payment_method='waiver').select_related('fee_structure')

    fee = tuition = waived = None
    paid = Decimal('0.00')
    for payment in payments:
        paid += payment.amount_paid
        fee = fee or payment.fee_structure

    if fee is not None:
        component = fee.components.filter(name__iexact='tuition').first()
        tuition = component.amount if component else Decimal('0.00')
        waived = min(
            (tuition * Decimal(waiver.waiver_percentage) / Decimal('100')).quantize(Decimal('0.01')),
            fee.total_amount,
        )
        payment_status = 'Fully paid' if paid >= fee.total_amount - waived - Decimal('1') else 'Part paid'
    else:
        payment_status = 'Not paid yet'

    return {
        'waiver': waiver,
        'student': waiver.student,
        'school_class': waiver.student.enrolled_class,
        'fee_total': fee.total_amount if fee else None,
        'tuition': tuition,
        'waived': waived,
        'paid': paid if fee else None,
        'payment_status': payment_status,
    }


def _build_report(session, term, school_class, status):
    waivers = FeeWaiverApproval.objects.select_related(
        'student__enrolled_class', 'session', 'term', 'approved_by')
    if session:
        waivers = waivers.filter(session=session)
    if term:
        waivers = waivers.filter(term=term)
    if school_class:
        waivers = waivers.filter(student__enrolled_class=school_class)
    if status:
        waivers = waivers.filter(status=status)

    rows = [_waiver_row(w) for w in sorted(waivers, key=lambda w: (w.session.name, str(w.term.start_date)) + _student_sort_key(w))]

    by_pct = OrderedDict((p, 0) for p in WAIVER_PERCENTAGES)
    per_class = OrderedDict()
    total_waived = Decimal('0.00')
    for row in rows:
        by_pct[row['waiver'].waiver_percentage] = by_pct.get(row['waiver'].waiver_percentage, 0) + 1
        key = str(row['school_class']) if row['school_class'] else 'No class'
        bucket = per_class.setdefault(key, {'count': 0, 'waived': Decimal('0.00'), 'unpaid': 0})
        bucket['count'] += 1
        if row['waived'] is not None:
            bucket['waived'] += row['waived']
            total_waived += row['waived']
        else:
            bucket['unpaid'] += 1

    # Older-style records: before FeeWaiverApproval, waivers were saved as
    # Payment rows with payment_method="waiver" (2025/2026 Second Term).
    legacy = Payment.objects.filter(payment_method='waiver').select_related(
        'student__enrolled_class', 'session', 'term', 'fee_structure')
    if session:
        legacy = legacy.filter(session=session)
    if term:
        legacy = legacy.filter(term=term)
    if school_class:
        legacy = legacy.filter(student__enrolled_class=school_class)
    legacy = list(legacy.order_by('session__start_date', 'term__start_date', 'student__last_name')) if not status else []

    return {
        'rows': rows,
        'by_pct': [(p, n) for p, n in by_pct.items() if n],
        'per_class': sorted(per_class.items()),
        'total_waived': total_waived,
        'unpaid_count': sum(1 for r in rows if r['waived'] is None),
        'legacy': legacy,
        'legacy_total': sum((p.amount_paid for p in legacy), Decimal('0.00')),
    }


@login_required(login_url='login')
def waiver_report(request):
    session, term, school_class, status = _report_filters(request.GET)
    if not request.GET:  # first visit: default to the current session
        session = Session.objects.filter(current=True).first()

    context = _build_report(session, term, school_class, status)
    context.update({
        'sessions': Session.objects.order_by('-start_date'),
        'terms_by_session': _terms_by_session(),
        'classes': SchoolClass.objects.order_by('name', 'arm'),
        'statuses': WAIVER_STATUSES,
        'selected_session': session,
        'selected_term': term,
        'selected_class': school_class,
        'selected_status': status,
        'export_query': urlencode({
            'session': session.pk if session else '', 'term': term.pk if term else '',
            'class': school_class.pk if school_class else '', 'status': status,
        }),
    })
    return render(request, 'src/waiver_report.html', context)


@login_required(login_url='login')
def waiver_report_export(request):
    session, term, school_class, status = _report_filters(request.GET)
    report = _build_report(session, term, school_class, status)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Waivers'
    bold = Font(bold=True)
    title = ' '.join(filter(None, [
        'Fee Waiver Report',
        session.name if session else 'All sessions',
        term.name if term else '',
        str(school_class) if school_class else '',
        status.title() if status else '',
    ]))
    ws.append([title])
    ws['A1'].font = Font(bold=True, size=13)
    ws.append([])
    headers = ['Student', 'Reg No', 'Class', 'Session', 'Term', 'Waiver %', 'Status',
               'Fee Total', 'Tuition', 'Amount Waived', 'Amount Paid', 'Payment', 'Approved By', 'Date']
    ws.append(headers)
    for cell in ws[3]:
        cell.font = bold

    def num(value):
        return float(value) if value is not None else None

    for row in report['rows']:
        w = row['waiver']
        ws.append([
            f"{row['student'].first_name} {row['student'].last_name}",
            row['student'].admission_number,
            str(row['school_class']) if row['school_class'] else '',
            w.session.name, w.term.name, w.waiver_percentage, w.status.title(),
            num(row['fee_total']), num(row['tuition']), num(row['waived']), num(row['paid']),
            row['payment_status'], str(w.approved_by or ''), w.created_at.strftime('%Y-%m-%d'),
        ])
    ws.append([])
    ws.append(['Total waivers', len(report['rows']), '', '', '', '', '', '', 'Total waived',
               float(report['total_waived'])])
    ws.cell(row=ws.max_row, column=1).font = bold
    ws.cell(row=ws.max_row, column=9).font = bold

    summary = wb.create_sheet('By class')
    summary.append(['Class', 'Waivers', 'Amount Waived', 'Not paid yet'])
    for cell in summary[1]:
        cell.font = bold
    for name, bucket in report['per_class']:
        summary.append([name, bucket['count'], float(bucket['waived']), bucket['unpaid']])

    if report['legacy']:
        legacy = wb.create_sheet('Older waiver records')
        legacy.append(['Student', 'Reg No', 'Class', 'Session', 'Term', 'Amount Waived', 'Fee Total', 'Date'])
        for cell in legacy[1]:
            cell.font = bold
        for p in report['legacy']:
            legacy.append([
                f"{p.student.first_name} {p.student.last_name}", p.student.admission_number,
                str(p.student.enrolled_class or ''), p.session.name, p.term.name, float(p.amount_paid),
                num(p.fee_structure.total_amount if p.fee_structure else None), p.payment_date.strftime('%Y-%m-%d'),
            ])

    for sheet in wb.worksheets:
        for column in sheet.columns:
            width = max((len(str(c.value)) for c in column if c.value is not None and c.row > (1 if sheet is ws else 0)), default=8)
            sheet.column_dimensions[column[0].column_letter].width = min(max(width + 2, 10), 40)

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    filename = '_'.join(filter(None, ['Waivers', session.name if session else 'All', term.name if term else '',
                                      str(school_class) if school_class else ''])).replace('/', '-').replace(' ', '_')
    response['Content-Disposition'] = f'attachment; filename="{filename}.xlsx"'
    wb.save(response)
    return response
