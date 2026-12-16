from decimal import Decimal

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from .forms import (
    ReservationFilterForm,
    ReservationForm,
    ServiceFinishForm,
    ServiceLogForm,
    VehicleForm,
    VehicleSearchForm,
)
from .models import Reservation, ServiceLog, Vehicle


class HomeView(TemplateView):
    template_name = 'fleet/home.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context['vehicle_count'] = Vehicle.objects.count()
        context['available_count'] = Vehicle.objects.filter(status='available').count()
        context['rented_count'] = Vehicle.objects.filter(status='rented').count()
        context['service_count'] = Vehicle.objects.filter(status='service').count()

        user = self.request.user

        if user.is_authenticated:
            reservations = (
                Reservation.objects.all()
                if user.is_staff
                else user.reservations.all()
            )

            context['my_active_count'] = reservations.filter(
                status__in=['pending', 'active']
            ).count()

        return context


# ---------- Lista pojazdów ----------

def vehicle_list(request):
    vehicles = Vehicle.objects.all()
    form = VehicleSearchForm(request.GET)

    if form.is_valid():
        query = form.cleaned_data.get('query')
        status = form.cleaned_data.get('status')

        if query:
            vehicles = vehicles.filter(
                Q(brand__icontains=query) |
                Q(model__icontains=query) |
                Q(registration_number__icontains=query)
            )

        if status:
            vehicles = vehicles.filter(status=status)

    context = {
        'vehicles': vehicles,
        'form': form,
    }

    return render(request, 'fleet/vehicle_list.html', context)


# ---------- Szczegóły pojazdu ----------

def vehicle_detail(request, id):
    vehicle = get_object_or_404(Vehicle, id=id)

    reservations = vehicle.reservations.all().order_by('-start_date')
    service_logs = vehicle.service_logs.all().order_by('-service_date', '-id')

    context = {
        'vehicle': vehicle,
        'reservations': reservations,
        'service_logs': service_logs,
    }

    return render(request, 'fleet/vehicle_detail.html', context)


# ---------- Rezerwacje użytkownika ----------

@login_required
def my_reservations(request):
    # Administrator widzi rezerwacje wszystkich pracowników,
    # zwykły użytkownik tylko swoje.
    if request.user.is_staff:
        reservations = Reservation.objects.all()
    else:
        reservations = Reservation.objects.filter(user=request.user)

    reservations = reservations.select_related(
        'vehicle', 'user'
    ).order_by('-start_date')

    form = ReservationFilterForm(request.GET)

    if form.is_valid():
        query = form.cleaned_data.get('query')
        status = form.cleaned_data.get('status')

        if query:
            reservations = reservations.filter(
                Q(purpose__icontains=query) |
                Q(vehicle__brand__icontains=query) |
                Q(vehicle__model__icontains=query) |
                Q(vehicle__registration_number__icontains=query)
            )

        if status:
            reservations = reservations.filter(status=status)

    context = {
        'reservations': reservations,
        'form': form,
        'show_all': request.user.is_staff,
    }

    return render(request, 'fleet/my_reservations.html', context)


# ---------- Dodawanie pojazdu ----------

@staff_member_required(login_url='login')
def vehicle_create(request):
    if request.method == 'POST':
        form = VehicleForm(request.POST)

        if form.is_valid():
            vehicle = form.save()

            messages.success(
                request,
                f"Dodano nowy pojazd {vehicle}."
            )

            return redirect('vehicle_detail', id=vehicle.id)

    else:
        form = VehicleForm()

    return render(request, 'fleet/form.html', {
        'form': form,
        'page_title': 'Dodaj nowy pojazd',
        'submit_label': 'Zapisz pojazd',
        'cancel_url': reverse('vehicle_list'),
    })


# ---------- Edycja pojazdu ----------

@staff_member_required(login_url='login')
def vehicle_edit(request, id):
    vehicle = get_object_or_404(Vehicle, id=id)

    if request.method == 'POST':
        form = VehicleForm(request.POST, instance=vehicle)

        if form.is_valid():
            vehicle = form.save()
            messages.success(
                request,
                f"Zapisano zmiany dla pojazdu {vehicle}."
            )
            return redirect('vehicle_detail', id=vehicle.id)
    else:
        form = VehicleForm(instance=vehicle)

    return render(request, 'fleet/form.html', {
        'form': form,
        'page_title': 'Edytuj pojazd',
        'subtitle': (
            f'{vehicle.brand} {vehicle.model} '
            f'({vehicle.registration_number})'
        ),
        'submit_label': 'Zapisz zmiany',
        'cancel_url': reverse('vehicle_detail', args=[vehicle.id]),
    })

# ---------- Dodawanie wpisu serwisowego ----------

def _can_add_service_log(user):
    return user.is_authenticated and (
        user.is_staff or user.has_perm('fleet.add_servicelog')
    )

@user_passes_test(_can_add_service_log, login_url='login')
def service_log_create(request, id):
    vehicle = get_object_or_404(Vehicle, id=id)

    if request.method == 'POST':
        form = ServiceLogForm(request.POST)

        if form.is_valid():
            service_log = form.save(commit=False)
            service_log.vehicle = vehicle
            service_log.save()

            messages.success(
                request,
                f'Dodano wpis serwisowy dla pojazdu {vehicle}.'
            )

            return redirect('vehicle_detail', id=vehicle.id)

    else:
        form = ServiceLogForm()

    return render(request, 'fleet/form.html', {
        'form': form,
        'page_title': 'Dodaj wpis serwisowy',
        'subtitle': (
            f'{vehicle.brand} {vehicle.model} '
            f'({vehicle.registration_number})'
        ),
        'submit_label': 'Zapisz wpis serwisowy',
        'cancel_url': reverse('vehicle_detail', args=[vehicle.id]),
    })


# ---------- Przekazanie do serwisu i zakończenie serwisu ----------

@user_passes_test(_can_add_service_log, login_url='login')
@require_POST
def vehicle_start_service(request, id):
    vehicle = get_object_or_404(Vehicle, id=id)

    if vehicle.status != 'available':
        messages.error(
            request,
            'Do serwisu można przekazać wyłącznie pojazd o statusie Dostępny.'
        )
        return redirect('vehicle_detail', id=vehicle.id)

    vehicle.status = 'service'
    vehicle.save(update_fields=['status'])

    messages.success(
        request,
        f'Pojazd {vehicle} został przekazany do serwisu.'
    )
    return redirect('vehicle_detail', id=vehicle.id)


@user_passes_test(_can_add_service_log, login_url='login')
def vehicle_finish_service(request, id):
    vehicle = get_object_or_404(Vehicle, id=id)

    if vehicle.status != 'service':
        messages.error(
            request,
            'Ten pojazd nie znajduje się obecnie w serwisie.'
        )
        return redirect('vehicle_detail', id=vehicle.id)

    if request.method == 'POST':
        form = ServiceFinishForm(request.POST)

        if form.is_valid():
            description = (form.cleaned_data.get('description') or '').strip()
            cost = form.cleaned_data.get('cost')

            with transaction.atomic():
                vehicle.status = 'available'
                vehicle.save(update_fields=['status'])

                ServiceLog.objects.create(
                    vehicle=vehicle,
                    service_date=timezone.localdate(),
                    description=description or 'Zakończenie serwisu',
                    cost=cost if cost is not None else Decimal('0.00'),
                )

            messages.success(
                request,
                f'Zakończono serwis pojazdu {vehicle}. Status zmieniono na Dostępny.'
            )
            return redirect('vehicle_detail', id=vehicle.id)
    else:
        form = ServiceFinishForm()

    return render(request, 'fleet/form.html', {
        'form': form,
        'page_title': 'Zakończ serwis pojazdu',
        'subtitle': (
            f'{vehicle.brand} {vehicle.model} '
            f'({vehicle.registration_number})'
        ),
        'submit_label': 'Zakończ serwis',
        'cancel_url': reverse('vehicle_detail', args=[vehicle.id]),
    })

@login_required
def reservation_create(request):
    if request.method == 'POST':
        form = ReservationForm(request.POST)
        if form.is_valid():
            reservation = form.save(commit=False)
            reservation.user = request.user
            reservation.save()
            messages.success(
                request,
                f'Dodano rezerwację pojazdu {reservation.vehicle} '
                f'({reservation.start_date} – {reservation.end_date}).'
            )
            return redirect('my_reservations')
    else:
        form = ReservationForm()

    return render(request, 'fleet/reservation_form.html', {
        'form': form,
    })

# ---------- Anulowanie rezerwacji ----------

@login_required
@require_POST
def reservation_delete(request, id):
    reservation = get_object_or_404(Reservation, id=id)

    if reservation.user != request.user and not request.user.is_staff:
        return HttpResponseForbidden('Nie masz uprawnień do anulowania tej rezerwacji.')

    vehicle_label = str(reservation.vehicle)
    reservation.delete()
    messages.success(
        request,
        f'Anulowano rezerwację pojazdu {vehicle_label}.'
    )
    return redirect('my_reservations')

# ---------- Serwis API (JSON) ----------

JSON_OPTIONS = {
    'ensure_ascii': False,
    'indent': 2,
}


def _vehicle_to_dict(vehicle):
    return {
        'id': vehicle.id,
        'brand': vehicle.brand,
        'model': vehicle.model,
        'registration_number': vehicle.registration_number,
        'production_year': vehicle.production_year,
        'mileage': vehicle.mileage,
        'status': vehicle.status,
        'status_display': vehicle.get_status_display(),
        'url': reverse('api_vehicle_detail', args=[vehicle.id]),
    }


def api_vehicle_list(request):
    """
    GET /api/vehicles/

    Opcjonalny parametr:
    ?status=available
    ?status=rented
    ?status=service
    """

    vehicles = Vehicle.objects.all().order_by('id')

    status = request.GET.get('status')

    if status:
        allowed = [
            code for code, _ in Vehicle.STATUS_CHOICES
        ]

        if status not in allowed:
            return JsonResponse(
                {
                    'error': f'Nieznany status: {status}',
                    'allowed': allowed,
                },
                status=400,
                json_dumps_params=JSON_OPTIONS,
            )

        vehicles = vehicles.filter(status=status)

    results = [
        _vehicle_to_dict(vehicle)
        for vehicle in vehicles
    ]

    return JsonResponse(
        {
            'count': len(results),
            'results': results,
        },
        json_dumps_params=JSON_OPTIONS,
    )


def api_vehicle_detail(request, id):
    """
    GET /api/vehicles/<id>/

    Zwraca dane pojazdu oraz 5 ostatnich wpisów serwisowych.
    """

    try:
        vehicle = Vehicle.objects.get(id=id)

    except Vehicle.DoesNotExist:
        return JsonResponse(
            {
                'error': f'Pojazd o id {id} nie istnieje',
            },
            status=404,
            json_dumps_params=JSON_OPTIONS,
        )

    data = _vehicle_to_dict(vehicle)

    data['service_logs'] = [
        {
            'date': log.service_date.isoformat(),
            'description': log.description,
            'cost': str(log.cost),
        }
        for log in vehicle.service_logs.order_by('-service_date')[:5]
    ]

    return JsonResponse(
        data,
        json_dumps_params=JSON_OPTIONS,
    )
