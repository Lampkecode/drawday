from django.db.models import Max

from assembly.samples import SAMPLE_TEMPLATES
from assembly.schema import validate_spec

from .models import Lender, LenderFormatTemplate, TemplateVersion


def publish_version(template, spec, notes=""):
    """Publish an immutable new version of a template and make it active."""
    validate_spec(spec)
    next_version = (template.versions.aggregate(m=Max("version"))["m"] or 0) + 1
    template.versions.update(is_active=False)
    return TemplateVersion.objects.create(
        template=template, version=next_version, spec=spec, is_active=True, notes=notes
    )


def install_sample_templates():
    """Idempotently install the three shipped sample lender templates."""
    installed = []
    for lender_name, template_name, spec in SAMPLE_TEMPLATES:
        lender, _ = Lender.objects.get_or_create(name=lender_name)
        template, _ = LenderFormatTemplate.objects.get_or_create(lender=lender, name=template_name)
        active = template.active_version
        if active is None or active.spec != spec:
            installed.append(publish_version(template, spec, notes="sample template"))
    return installed
