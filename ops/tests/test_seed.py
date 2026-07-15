import pytest
from django.core.management import call_command

from accounts.models import Account
from draws.models import Draw
from jobs.models import Job, SOVLineItem
from lenders.models import Lender


@pytest.mark.django_db
def test_seed_demo_loads_expected_shape():
    call_command("seed_demo")

    assert Account.objects.count() == 2
    # 3 invented samples + the real-world library formats
    assert Lender.objects.count() == 5
    assert Job.objects_all_accounts.count() == 6
    assert Draw.objects_all_accounts.count() >= 10

    # Every job has a populated SOV whose line budgets never go negative
    for job in Job.objects_all_accounts.all():
        sov = job.sovs.first()
        assert sov is not None
        lines = list(sov.line_items.all())
        assert len(lines) == 25
        for line in lines:
            assert 0 <= line.pct_complete_bps <= 10_000
            assert line.previously_drawn_cents <= line.budget_cents

    # Demo includes the retention-hook states: in-flight, returned, funded
    statuses = set(Draw.objects_all_accounts.values_list("status", flat=True))
    assert {"submitted", "returned", "funded", "draft"} <= statuses

    # Re-run without --reset refuses rather than duplicating
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("seed_demo")

    call_command("seed_demo", "--reset")
    assert Account.objects.count() == 2
    assert SOVLineItem.objects_all_accounts.count() == 6 * 25
