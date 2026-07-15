from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.text import slugify
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.models import audit
from accounts.tenancy import TenantRequiredMixin
from core import money
from draws.models import Draw
from lenders.models import TemplateVersion

from . import sov_service
from .forms import JobForm
from .models import SOV, Job


@login_required
def home(request):
    """Landing page. Full dashboard is Phase 5; this shows the live basics
    so the underbilling hook is visible from day one."""

    if request.account is None:
        return render(request, "ops/staff_home.html")
    jobs = list(
        Job.objects.filter(status=Job.Status.ACTIVE)
        .select_related("lender_profile__lender")
        .prefetch_related("sovs__line_items")
    )
    total_underbilling = sum(j.underbilling_cents() for j in jobs)
    daily_cost = sum(j.daily_carrying_cost_cents() for j in jobs)
    draws_in_flight = (
        Draw.objects.filter(status__in=[Draw.Status.SUBMITTED, Draw.Status.RETURNED])
        .select_related("job")
        .order_by("submitted_at")
    )
    return render(
        request,
        "home.html",
        {
            "jobs": jobs,
            "total_underbilling": total_underbilling,
            "daily_cost": daily_cost,
            "draws_in_flight": draws_in_flight,
        },
    )


class JobListView(TenantRequiredMixin, ListView):
    model = Job
    template_name = "jobs/job_list.html"
    context_object_name = "jobs"

    def get_queryset(self):
        return (
            Job.objects.select_related("lender_profile__lender")
            .prefetch_related("sovs__line_items", "draws")
            .order_by("status", "name")
        )


class JobDetailView(TenantRequiredMixin, DetailView):
    model = Job
    template_name = "jobs/job_detail.html"
    context_object_name = "job"

    def get_queryset(self):
        return Job.objects.select_related("lender_profile__lender")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        sov = self.object.sov
        ctx["sov"] = sov
        ctx["line_items"] = sov.line_items.all() if sov else []
        ctx["sov_totals"] = sov.totals() if sov else None
        ctx["draws"] = self.object.draws.order_by("-number")
        ctx["underbilling"] = self.object.underbilling_cents()
        ctx["daily_cost"] = self.object.daily_carrying_cost_cents()
        ctx["template_versions"] = _template_version_choices(self.object)
        return ctx


class JobCreateView(TenantRequiredMixin, CreateView):
    model = Job
    form_class = JobForm
    template_name = "jobs/job_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        SOV.objects_all_accounts.create(account=self.object.account, job=self.object)
        audit("job.created", actor=self.request.user, target=self.object)
        messages.success(self.request, f"Job “{self.object.name}” created.")
        return response

    def get_success_url(self):
        return reverse_lazy("job_detail", kwargs={"pk": self.object.pk})


class JobUpdateView(TenantRequiredMixin, UpdateView):
    model = Job
    form_class = JobForm
    template_name = "jobs/job_form.html"

    def get_queryset(self):
        return Job.objects.all()

    def form_valid(self, form):
        response = super().form_valid(form)
        audit(
            "job.updated",
            actor=self.request.user,
            target=self.object,
            detail={"changed": form.changed_data},
        )
        messages.success(self.request, "Job updated.")
        return response

    def get_success_url(self):
        return reverse_lazy("job_detail", kwargs={"pk": self.object.pk})


def _display_dollars(cents):
    return money.cents_to_display(cents).lstrip("$") if cents else ""


def _display_pct(bps):
    return money.bps_to_display(bps).rstrip("%") if bps else ""


def _editor_rows(row_states):
    """Convert save_grid row states (or fresh lines) into template-ready rows."""
    rows = []
    for state in row_states:
        row, line, errors = state["row"], state["line"], state["errors"]
        rows.append(
            {
                "prefix": f"line-{line.pk}" if line else None,
                "description": row["description"],
                "division": row["division"],
                "budget": _display_dollars(row.get("budget_cents", 0)),
                "pct": _display_pct(row.get("pct_complete_bps", 0)),
                "drawn": _display_dollars(row.get("previously_drawn_cents", 0)),
                "request": _display_dollars(row.get("current_request_cents", 0)),
                "budget_cents": row.get("budget_cents", 0),
                "pct_bps": row.get("pct_complete_bps", 0),
                "drawn_cents": row.get("previously_drawn_cents", 0),
                "request_cents": row.get("current_request_cents", 0),
                "errors": errors,
            }
        )
    return rows


@login_required
def sov_edit(request, pk):
    if request.account is None:
        raise Http404
    job = get_object_or_404(Job.objects.select_related("lender_profile__lender"), pk=pk)
    sov = job.sov
    if sov is None:  # jobs created before SOV auto-creation
        sov = SOV.objects_all_accounts.create(account=job.account, job=job)

    rows = None
    if request.method == "POST":
        saved, row_states = sov_service.save_grid(sov, request.POST, request.user)
        if saved:
            messages.success(request, "Schedule of Values saved.")
            return redirect("sov_edit", pk=job.pk)
        messages.error(request, "Fix the highlighted cells — nothing was saved.")
        rows = _editor_rows(row_states)

    if rows is None:
        rows = []
        for line in sov.line_items.all():
            rows.append(
                {
                    "prefix": f"line-{line.pk}",
                    "description": line.description,
                    "division": line.division,
                    "budget": _display_dollars(line.budget_cents),
                    "pct": _display_pct(line.pct_complete_bps),
                    "drawn": _display_dollars(line.previously_drawn_cents),
                    "request": _display_dollars(line.current_request_cents),
                    "budget_cents": line.budget_cents,
                    "pct_bps": line.pct_complete_bps,
                    "drawn_cents": line.previously_drawn_cents,
                    "request_cents": line.current_request_cents,
                    "errors": {},
                }
            )

    return render(
        request,
        "jobs/sov_edit.html",
        {
            "job": job,
            "sov": sov,
            "rows": rows,
            "new_rows": range(5),
            "template_versions": _template_version_choices(job),
        },
    )


def _template_version_choices(job):
    return (
        TemplateVersion.objects.filter(is_active=True)
        .select_related("template__lender")
        .order_by("template__lender__name")
    )


@login_required
def sov_import(request, pk):
    if request.account is None:
        raise Http404
    job = get_object_or_404(Job.objects.all(), pk=pk)
    sov = job.sov
    error = None
    if request.method == "POST" and request.FILES.get("file"):
        try:
            count = sov_service.import_csv(sov, request.FILES["file"].read(), request.user)
        except sov_service.CSVImportError as exc:
            error = str(exc)
        else:
            messages.success(request, f"Imported {count} lines.")
            return redirect("sov_edit", pk=job.pk)
    return render(request, "jobs/sov_import.html", {"job": job, "error": error})


@login_required
def package_pdf(request, pk):
    """Download the rendered draw package (cover + SOV) for any active
    lender template — the Phase 2 gate demo. Draw assembly with uploaded
    artifacts pins the template on the Draw itself in Phase 3."""
    from assembly.render import render_package_pdf
    from assembly.snapshot import build_snapshot

    if request.account is None:
        raise Http404
    job = get_object_or_404(Job.objects.select_related("lender_profile__lender"), pk=pk)
    template_version = get_object_or_404(
        TemplateVersion.objects.filter(is_active=True), pk=request.GET.get("tv")
    )
    snapshot = build_snapshot(job)
    pdf = render_package_pdf(snapshot, template_version.spec)
    filename = (
        f"{slugify(job.name)}-draw-{snapshot['draw']['number']}-"
        f"{slugify(template_version.template.lender.name)}.pdf"
    )
    audit(
        "package.rendered",
        actor=request.user,
        target=job,
        detail={"template_version": template_version.pk, "filename": filename},
    )
    import io as _io

    return FileResponse(_io.BytesIO(pdf), as_attachment=True, filename=filename)


@login_required
def job_delete(request, pk):
    if request.method != "POST" or request.account is None:
        return redirect("job_list")
    job = get_object_or_404(Job.objects.all(), pk=pk)
    audit("job.deleted", actor=request.user, target=job, detail={"name": job.name})
    job.delete()
    messages.success(request, f"Job “{job.name}” deleted.")
    return redirect("job_list")
