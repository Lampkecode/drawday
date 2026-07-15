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


def _install(entries, notes):
    installed = []
    for lender_name, region, template_name, spec in entries:
        lender, created = Lender.objects.get_or_create(
            name=lender_name, defaults={"region": region}
        )
        template, _ = LenderFormatTemplate.objects.get_or_create(lender=lender, name=template_name)
        active = template.active_version
        if active is None or active.spec != spec:
            installed.append(publish_version(template, spec, notes=notes))
    return installed


def install_sample_templates():
    """Idempotently install the three invented sample lender templates."""
    return _install(
        [(name, "", template_name, spec) for name, template_name, spec in SAMPLE_TEMPLATES],
        notes="sample template",
    )


def install_library_templates():
    """Idempotently install real-world formats transcribed from public
    source documents (assembly/library.py)."""
    from assembly.library import REAL_TEMPLATES

    return _install(REAL_TEMPLATES, notes="transcribed from public source (see library.py)")
