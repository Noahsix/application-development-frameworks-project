from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import Group, Permission

from .models import Reservation, ServiceLog, Vehicle

User = get_user_model()

class ModelValidationTests(TestCase):
    def setUp(self):
        self.vehicle = Vehicle.objects.create(
            brand='Toyota',
            model='Corolla',
            registration_number='SC 11111',
            production_year=2022,
            mileage=35000,
            status='available',
        )

    def test_valid_vehicle_and_reservation_save(self):
        vehicle = Vehicle(
            brand='Skoda',
            model='Octavia',
            registration_number='SC 22222',
            production_year=2021,
            mileage=50000,
            status='available',
        )
        vehicle.full_clean()
        vehicle.save()

        reservation = Reservation(
            vehicle=vehicle,
            customer_name='Jan Kowalski',
            customer_email='jan.kowalski@example.com',
            start_date=date(2026, 5, 10),
            end_date=date(2026, 5, 15),
        )
        reservation.full_clean()
        reservation.save()

        self.assertEqual(Vehicle.objects.count(), 2)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_reservation_with_end_date_before_start_date_fails_validation(self):
        reservation = Reservation(
            vehicle=self.vehicle,
            customer_name='Anna Nowak',
            customer_email='anna.nowak@example.com',
            start_date=date(2026, 5, 15),
            end_date=date(2026, 5, 10),
        )
        with self.assertRaises(ValidationError) as ctx:
            reservation.full_clean()

        self.assertIn('end_date', ctx.exception.message_dict)

    def test_vehicle_with_negative_mileage_fails_validation(self):
        vehicle = Vehicle(
            brand='Ford',
            model='Focus',
            registration_number='SC 33333',
            production_year=2020,
            mileage=-100,
            status='available',
        )
        with self.assertRaises(ValidationError) as ctx:
            vehicle.full_clean()

        self.assertIn('mileage', ctx.exception.message_dict)

class PermissionsTests(TestCase):
    def setUp(self):
        self.regular_user = User.objects.create_user(
            username='pracownik_test',
            password='password123',
            is_staff=False,
        )
        self.staff_user = User.objects.create_user(
            username='admin_test',
            password='password123',
            is_staff=True,
        )
        self.serviceman_user = User.objects.create_user(
            username='serwisant_test',
            password='password123',
            is_staff=False,
        )
        serviceman_group, _ = Group.objects.get_or_create(name='Serwisant')
        add_service_perm = Permission.objects.get(
            content_type__app_label='fleet',
            codename='add_servicelog',
        )
        serviceman_group.permissions.add(add_service_perm)
        self.serviceman_user.groups.add(serviceman_group)

        self.vehicle = Vehicle.objects.create(
            brand='Toyota',
            model='Corolla',
            registration_number='SC 77777',
            production_year=2022,
            mileage=25000,
            status='available',
        )

    def test_anonymous_user_is_redirected_from_my_reservations(self):
        url = reverse('my_reservations')
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_regular_user_cannot_access_vehicle_create(self):
        self.client.force_login(self.regular_user)
        url = reverse('vehicle_create')
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_staff_user_can_access_vehicle_create(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse('vehicle_create'))
        self.assertEqual(response.status_code, 200)

    def test_regular_user_cannot_access_service_log_create(self):
        self.client.force_login(self.regular_user)
        url = reverse('service_log_create', args=[self.vehicle.id])
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_serviceman_can_access_service_log_create(self):
        self.client.force_login(self.serviceman_user)
        url = reverse('service_log_create', args=[self.vehicle.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_serviceman_cannot_access_vehicle_create(self):
        self.client.force_login(self.serviceman_user)
        url = reverse('vehicle_create')
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('login')}?next={url}")

class ViewsAndApiTests(TestCase):
    def setUp(self):
        self.toyota = Vehicle.objects.create(
            brand='Toyota',
            model='Corolla',
            registration_number='SC 12345',
            production_year=2021,
            mileage=45000,
            status='available',
        )
        self.ford = Vehicle.objects.create(
            brand='Ford',
            model='Focus',
            registration_number='SC 99999',
            production_year=2019,
            mileage=120000,
            status='service',
        )

    def test_vehicle_list_filters_by_query(self):
        response = self.client.get(reverse('vehicle_list'), {'query': 'Toyota'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Corolla')
        self.assertNotContains(response, 'Focus')

    def test_vehicle_detail_returns_200(self):
        response = self.client.get(reverse('vehicle_detail', args=[self.toyota.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'SC 12345')

    def test_api_vehicle_list_returns_json_and_supports_status_filter(self):
        response = self.client.get(reverse('api_vehicle_list'))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('count', data)
        self.assertIn('results', data)
        self.assertEqual(data['count'], 2)

        filtered = self.client.get(reverse('api_vehicle_list'), {'status': 'service'})
        self.assertEqual(filtered.status_code, 200)
        filtered_data = filtered.json()
        self.assertEqual(filtered_data['count'], 1)
        self.assertEqual(filtered_data['results'][0]['registration_number'], 'SC 99999')

    def test_api_vehicle_detail_returns_404_for_missing_vehicle(self):
        response = self.client.get(reverse('api_vehicle_detail', args=[999]))
        self.assertEqual(response.status_code, 404)
        self.assertIn('error', response.json())


class ServiceWorkflowTests(TestCase):
    def setUp(self):
        self.regular_user = User.objects.create_user(
            username='pracownik_srv',
            password='password123',
            is_staff=False,
        )
        self.staff_user = User.objects.create_user(
            username='admin_srv',
            password='password123',
            is_staff=True,
        )
        self.serviceman_user = User.objects.create_user(
            username='serwisant_srv',
            password='password123',
            is_staff=False,
        )
        serviceman_group, _ = Group.objects.get_or_create(name='Serwisant')
        add_service_perm = Permission.objects.get(
            content_type__app_label='fleet',
            codename='add_servicelog',
        )
        serviceman_group.permissions.add(add_service_perm)
        self.serviceman_user.groups.add(serviceman_group)

        self.available_vehicle = Vehicle.objects.create(
            brand='Toyota',
            model='Corolla',
            registration_number='SC 10001',
            production_year=2022,
            mileage=20000,
            status='available',
        )
        self.rented_vehicle = Vehicle.objects.create(
            brand='Skoda',
            model='Octavia',
            registration_number='SC 10002',
            production_year=2021,
            mileage=40000,
            status='rented',
        )
        self.service_vehicle = Vehicle.objects.create(
            brand='Ford',
            model='Focus',
            registration_number='SC 10003',
            production_year=2020,
            mileage=80000,
            status='service',
        )

    def test_regular_user_cannot_start_or_finish_service(self):
        self.client.force_login(self.regular_user)

        start_url = reverse('vehicle_start_service', args=[self.available_vehicle.id])
        resp_start = self.client.post(start_url)
        self.assertRedirects(resp_start, f"{reverse('login')}?next={start_url}")

        finish_url = reverse('vehicle_finish_service', args=[self.service_vehicle.id])
        resp_finish = self.client.post(finish_url)
        self.assertRedirects(resp_finish, f"{reverse('login')}?next={finish_url}")

    def test_serviceman_can_send_available_vehicle_to_service(self):
        self.client.force_login(self.serviceman_user)
        url = reverse('vehicle_start_service', args=[self.available_vehicle.id])
        response = self.client.post(url)
        self.assertRedirects(response, reverse('vehicle_detail', args=[self.available_vehicle.id]))

        self.available_vehicle.refresh_from_db()
        self.assertEqual(self.available_vehicle.status, 'service')

    def test_rented_vehicle_cannot_be_sent_to_service(self):
        self.client.force_login(self.staff_user)
        url = reverse('vehicle_start_service', args=[self.rented_vehicle.id])
        response = self.client.post(url)
        self.assertRedirects(response, reverse('vehicle_detail', args=[self.rented_vehicle.id]))

        self.rented_vehicle.refresh_from_db()
        self.assertEqual(self.rented_vehicle.status, 'rented')

    def test_finish_service_with_empty_description_creates_default_log(self):
        self.client.force_login(self.serviceman_user)
        url = reverse('vehicle_finish_service', args=[self.service_vehicle.id])

        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 200)

        post_response = self.client.post(url, {'description': '', 'cost': ''})
        self.assertRedirects(post_response, reverse('vehicle_detail', args=[self.service_vehicle.id]))

        self.service_vehicle.refresh_from_db()
        self.assertEqual(self.service_vehicle.status, 'available')

        log = ServiceLog.objects.get(vehicle=self.service_vehicle)
        self.assertEqual(log.description, 'Zakończenie serwisu')
        self.assertEqual(log.cost, Decimal('0.00'))

    def test_finish_service_with_custom_description_and_cost(self):
        self.client.force_login(self.staff_user)
        url = reverse('vehicle_finish_service', args=[self.service_vehicle.id])

        response = self.client.post(url, {
            'description': 'Wymiana tarcz i klocków hamulcowych.',
            'cost': '850.50',
        })
        self.assertRedirects(response, reverse('vehicle_detail', args=[self.service_vehicle.id]))

        self.service_vehicle.refresh_from_db()
        self.assertEqual(self.service_vehicle.status, 'available')

        log = ServiceLog.objects.get(vehicle=self.service_vehicle)
        self.assertEqual(log.description, 'Wymiana tarcz i klocków hamulcowych.')
        self.assertEqual(log.cost, Decimal('850.50'))

    def test_finish_service_rejected_for_non_service_vehicle(self):
        self.client.force_login(self.staff_user)
        url = reverse('vehicle_finish_service', args=[self.available_vehicle.id])

        response = self.client.post(url, {'description': 'Test'})
        self.assertRedirects(response, reverse('vehicle_detail', args=[self.available_vehicle.id]))
        self.assertEqual(ServiceLog.objects.filter(vehicle=self.available_vehicle).count(), 0)