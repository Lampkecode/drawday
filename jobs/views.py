from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.models import audit
from accounts.tenancy import TenantRequiredMixin
from draws.models import Draw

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


@login_required
def job_delete(request, pk):
    if request.method != "POST" or request.account is None:
        return redirect("job_list")
    job = get_object_or_404(Job.objects.all(), pk=pk)
    audit("job.deleted", actor=request.user, target=job, detail={"name": job.name})
    job.delete()
    messages.success(request, f"Job “{job.name}” deleted.")
    return redirect("job_list")
