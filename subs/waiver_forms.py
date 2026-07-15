"""NC lien waiver form text for the four statutory combinations.

LEGAL REVIEW REQUIRED: this wording follows the customary structure of
North Carolina lien waivers (Chapter 44A) but has NOT been reviewed by
counsel. Before production use with real lenders, have a North Carolina
construction attorney confirm each form's sufficiency and any statutory
form requirements. DrawDay presents these forms as a convenience; nothing
here is legal advice.

Placeholders use {name} formatting against Waiver.form_data.
"""

from subs.models import Waiver

_COMMON_HEADER = (
    "Project: {job_name}, {job_address}, {job_city}, North Carolina\n"
    "Owner/Contracting entity: {entity_name}\n"
    "Undersigned claimant: {sub_name} ({sub_trade})\n"
)

FORMS = {
    Waiver.Type.CONDITIONAL_PROGRESS: {
        "title": "Conditional Waiver and Release of Lien Upon Progress Payment",
        "body": _COMMON_HEADER
        + "\nUpon receipt by the undersigned of a payment in the amount of {amount} "
        "for labor, services, or materials furnished to the project identified above, "
        "and when the payment has actually been received and has cleared the bank, "
        "this document shall become effective to release and waive any and all claims "
        "of lien on the real property and any rights against any labor or material bond "
        "the undersigned has for labor, services, or materials furnished through "
        "{through_date}.\n\n"
        "This waiver is CONDITIONAL and is of no effect until the payment described "
        "above has actually been received. This release does not cover any retention, "
        "or labor, services, or materials furnished after the date stated above.",
    },
    Waiver.Type.UNCONDITIONAL_PROGRESS: {
        "title": "Unconditional Waiver and Release of Lien Upon Progress Payment",
        "body": _COMMON_HEADER
        + "\nThe undersigned certifies receipt of payment in the amount of {amount} "
        "for labor, services, or materials furnished to the project identified above, "
        "and does hereby unconditionally release and waive any and all claims of lien "
        "on the real property and any rights against any labor or material bond for "
        "labor, services, or materials furnished through {through_date}.\n\n"
        "NOTICE: THIS DOCUMENT WAIVES THE CLAIMANT'S LIEN RIGHTS EFFECTIVE ON SIGNING, "
        "EVEN IF THE CLAIMANT HAS NOT BEEN PAID. DO NOT SIGN THIS DOCUMENT UNLESS THE "
        "CLAIMANT HAS ACTUALLY RECEIVED THE PAYMENT DESCRIBED ABOVE.\n\n"
        "This release does not cover any retention, or labor, services, or materials "
        "furnished after the date stated above.",
    },
    Waiver.Type.CONDITIONAL_FINAL: {
        "title": "Conditional Waiver and Release of Lien Upon Final Payment",
        "body": _COMMON_HEADER
        + "\nUpon receipt by the undersigned of the final payment in the amount of "
        "{amount} for the project identified above, and when the payment has actually "
        "been received and has cleared the bank, this document shall become effective "
        "to release and waive fully and finally any and all claims of lien on the real "
        "property and any rights against any labor or material bond arising from the "
        "undersigned's labor, services, or materials furnished to the project.\n\n"
        "This waiver is CONDITIONAL and is of no effect until the payment described "
        "above has actually been received.",
    },
    Waiver.Type.UNCONDITIONAL_FINAL: {
        "title": "Unconditional Waiver and Release of Lien Upon Final Payment",
        "body": _COMMON_HEADER
        + "\nThe undersigned certifies receipt of final payment in the amount of "
        "{amount} for the project identified above, and does hereby fully, finally, "
        "and unconditionally release and waive any and all claims of lien on the real "
        "property and any rights against any labor or material bond arising from the "
        "undersigned's labor, services, or materials furnished to the project.\n\n"
        "NOTICE: THIS DOCUMENT WAIVES THE CLAIMANT'S LIEN RIGHTS EFFECTIVE ON SIGNING, "
        "EVEN IF THE CLAIMANT HAS NOT BEEN PAID. DO NOT SIGN THIS DOCUMENT UNLESS THE "
        "CLAIMANT HAS ACTUALLY RECEIVED THE PAYMENT DESCRIBED ABOVE.",
    },
}

# ESIGN Act consent shown before signing. LEGAL REVIEW REQUIRED as above.
ESIGN_CONSENT_TEXT = (
    "By checking this box you agree to conduct this transaction electronically and to "
    "sign this document with an electronic signature, which will be as valid as a "
    "handwritten signature. You confirm you can view this document on your device. "
    "You may request a paper copy from the builder at any time."
)
ESIGN_CONSENT_VERSION = "2026-07-v1"


def render_form_text(waiver):
    form = FORMS[waiver.type]
    return form["title"], form["body"].format(**waiver.form_data)
