from allauth.account.adapter import DefaultAccountAdapter


class NoSignupAccountAdapter(DefaultAccountAdapter):
    """Public signup is closed: builder accounts are provisioned by the
    internal DrawDay admin during onboarding (spec §2)."""

    def is_open_for_signup(self, request):
        return False
