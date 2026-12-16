from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

from src.models import SchoolClass, Section, Student
from wallet.models import ParentAccount, ParentStudentLink, Wallet
from wallet.services.wallet_service import credit_wallet
from wallet.test_support import seed_site_context_fixtures

PASSWORD = 'TestPass123!'
EMAIL = 'delete-me@example.com'


def make_parent_with_child():
    user = User.objects.create_user(
        username=EMAIL, email=EMAIL, password=PASSWORD, first_name='Amina', last_name='Bello',
    )
    parent = ParentAccount.objects.create(user=user, phone_number='08011112222')
    section = Section.objects.create(name='Primary')
    school_class = SchoolClass.objects.create(name='P1', level='Primary 1', arm='A', section=section)
    student = Student.objects.create(
        admission_number='GIIA/DEL/1', first_name='Musa', last_name='Bello', enrolled_class=school_class,
    )
    ParentStudentLink.objects.create(parent_account=parent, student=student)
    return user, parent, student


class ApiDeleteAccountTests(TestCase):
    def setUp(self):
        self.user, self.parent, self.student = make_parent_with_child()
        self.client = APIClient()
        login = self.client.post('/api/auth/login/', {'identifier': EMAIL, 'password': PASSWORD}, format='json')
        self.assertEqual(login.status_code, 200)
        self.tokens = login.json()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.tokens['access']}")

    def test_wrong_password_is_rejected_and_nothing_changes(self):
        resp = self.client.post('/api/account/delete/', {'password': 'wrong'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertEqual(self.user.email, EMAIL)

    def test_delete_anonymizes_and_locks_out(self):
        resp = self.client.post('/api/account/delete/', {'password': PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 204)

        self.user.refresh_from_db()
        self.parent.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertFalse(self.user.has_usable_password())
        self.assertEqual((self.user.email, self.user.first_name, self.user.last_name), ('', '', ''))
        self.assertNotEqual(self.user.username, EMAIL)
        self.assertEqual(self.parent.phone_number, '')
        self.assertIsNotNone(self.parent.deleted_at)
        self.assertFalse(ParentStudentLink.objects.filter(parent_account=self.parent).exists())
        self.assertFalse(Wallet.objects.get(parent_account=self.parent).is_active)
        # The student record itself is untouched - only the link is gone.
        self.assertTrue(Student.objects.filter(pk=self.student.pk).exists())

        # The still-unexpired access token no longer works...
        self.assertEqual(self.client.get('/api/me/').status_code, 401)
        # ...the refresh token is revoked...
        self.assertTrue(BlacklistedToken.objects.filter(token__user=self.user).exists())
        anon = APIClient()
        self.assertEqual(anon.post('/api/auth/refresh/', {'refresh': self.tokens['refresh']}, format='json').status_code, 401)
        # ...and the old credentials can't log in.
        self.assertEqual(
            anon.post('/api/auth/login/', {'identifier': EMAIL, 'password': PASSWORD}, format='json').status_code, 401,
        )

    def test_same_email_can_register_again_after_deletion(self):
        self.client.post('/api/account/delete/', {'password': PASSWORD}, format='json')
        resp = APIClient().post('/api/auth/register/', {
            'first_name': 'Amina', 'last_name': 'Bello', 'email': EMAIL, 'phone_number': '08011112222',
            'password1': 'NewStrongPass456!', 'password2': 'NewStrongPass456!',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_blocked_while_wallet_has_balance(self):
        credit_wallet(self.parent.wallet.id, Decimal('5000.00'), 'DEL-TEST-1', 'test', 'test')
        resp = self.client.post('/api/account/delete/', {'password': PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 409)
        self.assertIn('5,000.00', resp.json()['detail'])
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)


class WebDeleteAccountTests(TestCase):
    def setUp(self):
        seed_site_context_fixtures()
        self.user, self.parent, _ = make_parent_with_child()
        self.client.login(username=EMAIL, password=PASSWORD)

    def test_page_renders(self):
        resp = self.client.get('/parent/account/delete/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Delete My Account')

    def test_requires_login(self):
        self.client.logout()
        resp = self.client.get('/parent/account/delete/')
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login/', resp['Location'])

    def test_post_deletes_and_logs_out(self):
        resp = self.client.post('/parent/account/delete/', {'password': PASSWORD})
        self.assertRedirects(resp, '/parent/login/', fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(self.client.get('/parent/dashboard/').status_code, 302)
