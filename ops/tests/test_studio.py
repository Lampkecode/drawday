import json

import pytest

from accounts.models import User
from lenders.models import Lender, LenderFormatTemplate
from lenders.services import install_sample_templates


@pytest.fixture
def staff(db):
    return User.objects.create_superuser(email="staff@drawday.local", password="pw-for-tests-1")


@pytest.fixture
def sample_template(db):
    install_sample_templates()
    return LenderFormatTemplate.objects.select_related("lender").first()


@pytest.mark.django_db
def test_studio_requires_staff(client, user_a, sample_template):
    client.force_login(user_a)
    for url in ["/ops/studio/", f"/ops/studio/{sample_template.pk}/"]:
        response = client.get(url)
        assert response.status_code in (302, 403)  # bounced to admin login


@pytest.mark.django_db
def test_studio_edit_page(client, staff, sample_template):
    client.force_login(staff)
    response = client.get(f"/ops/studio/{sample_template.pk}/")
    assert response.status_code == 200
    assert b"spec-editor" in response.content
    assert b"computed.balance_to_finish" in response.content  # field reference


@pytest.mark.django_db
def test_studio_preview_valid_and_invalid(client, staff, sample_template):
    client.force_login(staff)
    spec = sample_template.active_version.spec

    ok = client.post(
        f"/ops/studio/{sample_template.pk}/preview/",
        {"spec": json.dumps(spec), "section": "sov"},
    ).json()
    assert ok["ok"] and "Schedule of Values" in ok["html"] or "<table" in ok["html"]

    bad_spec = json.loads(json.dumps(spec))
    bad_spec["sov_layout"]["columns"][0]["field"] = "nope"
    bad = client.post(
        f"/ops/studio/{sample_template.pk}/preview/",
        {"spec": json.dumps(bad_spec), "section": "sov"},
    ).json()
    assert not bad["ok"]
    assert any("nope" in e for e in bad["errors"])


@pytest.mark.django_db
def test_studio_publish_creates_new_active_version(client, staff, sample_template):
    client.force_login(staff)
    spec = json.loads(json.dumps(sample_template.active_version.spec))
    spec["sov_layout"]["columns"][1]["label"] = "Work Item (renamed)"

    response = client.post(
        f"/ops/studio/{sample_template.pk}/publish/",
        {"spec": json.dumps(spec), "notes": "rename per bank email"},
    )
    assert response.status_code == 302
    versions = list(sample_template.versions.order_by("version"))
    assert len(versions) == 2
    assert not versions[0].is_active
    assert versions[1].is_active
    assert versions[1].spec["sov_layout"]["columns"][1]["label"] == "Work Item (renamed)"
    assert versions[0].spec["sov_layout"]["columns"][1]["label"] != "Work Item (renamed)"


@pytest.mark.django_db
def test_studio_create_clones_template(client, staff, sample_template):
    client.force_login(staff)
    lender = Lender.objects.create(name="New Bank of NC")
    source = sample_template.active_version
    response = client.post(
        "/ops/studio/",
        {"lender": lender.pk, "name": "Standard Draw", "clone_from": source.pk},
    )
    assert response.status_code == 302
    created = LenderFormatTemplate.objects.get(lender=lender, name="Standard Draw")
    active = created.active_version
    assert active.spec["sov_layout"] == source.spec["sov_layout"]
    assert "New Bank of NC" in active.spec["meta"]["display_name"]
