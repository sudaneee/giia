"""
Parent self-service account deletion, required by both Google Play and the
App Store for any app that lets users create an account.

This is an *anonymization*, not a row delete, and deliberately so:
Wallet/WalletTransaction/WalletPayment are on_delete=PROTECT and back the
school's real fee Payment records, which the school must keep for its own
accounting. So the financial ledger stays (tied to an anonymous, disabled
account), while everything that identifies the parent is wiped and the
account can never be logged into again:

- name, email, phone number cleared; username replaced with a placeholder
  (which also frees the email to register a brand-new account later)
- password made unusable and user deactivated (JWTAuthentication and
  ModelBackend both reject inactive users, so even an unexpired access
  token stops working immediately)
- every outstanding refresh token blacklisted
- all child links removed
- wallet deactivated

Shared by the HTML view and the JSON API so the rules only live here.
"""
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from ..models import ParentAccount, Wallet


class AccountDeletionBlocked(Exception):
    """Raised when the account can't be deleted yet; str(e) is user-facing."""


def delete_parent_account(user):
    with transaction.atomic():
        # Lock the wallet row so a concurrent credit can't land between the
        # balance check and the deactivation below.
        parent_account = ParentAccount.objects.select_for_update().get(user=user)
        wallet = Wallet.objects.select_for_update().get(parent_account=parent_account)

        if wallet.balance > 0:
            raise AccountDeletionBlocked(
                f'Your wallet still has a balance of ₦{wallet.balance:,.2f}. '
                'Please use it to pay fees or contact the school for a refund '
                'before deleting your account.'
            )

        parent_account.student_links.all().delete()

        wallet.is_active = False
        wallet.save(update_fields=['is_active', 'updated_at'])

        parent_account.phone_number = ''
        parent_account.deleted_at = timezone.now()
        parent_account.save(update_fields=['phone_number', 'deleted_at'])

        user.username = f'deleted-parent-{user.pk}'
        user.email = ''
        user.first_name = ''
        user.last_name = ''
        user.is_active = False
        user.set_unusable_password()
        user.save()

        for token in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=token)
