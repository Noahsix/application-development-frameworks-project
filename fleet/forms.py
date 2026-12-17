from datetime import date
from decimal import Decimal
from django import forms
from .models import Reservation, Vehicle, ServiceLog


class VehicleSearchForm(forms.Form):
    query = forms.CharField(
        required=False,
        label="Szukaj",
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Marka, model lub nr rejestracyjny...'
        })
    )
    status = forms.ChoiceField(
        required=False,
        label="Status",
        choices=[('', 'Wszystkie statusy')] + Vehicle.STATUS_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-select'
        })
    )


class ReservationFilterForm(forms.Form):
    query = forms.CharField(
        required=False,
        label="Szukaj",
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Cel wyjazdu, marka, model lub nr rejestracyjny...'
        })
    )
    status = forms.ChoiceField(
        required=False,
        label="Status rezerwacji",
        choices=[('', 'Wszystkie statusy')] + Reservation.STATUS_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-select'
        })
    )

class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ['brand', 'model', 'registration_number', 'production_year', 'mileage', 'status']
        widgets = {
            'brand': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'np. Toyota'}),
            'model': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'np. Corolla'}),
            'registration_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'np. SCZ 12345'}),
            'production_year': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'np. 2022'}),
            'mileage': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'np. 50000'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
        }
        error_messages = {
            'registration_number': {
                'unique': "Pojazd o tym numerze rejestracyjnym już istnieje w bazie.",
            },
        }
    def clean_registration_number(self):
        reg_number = self.cleaned_data['registration_number'].strip().upper()
        qs = Vehicle.objects.filter(registration_number__iexact=reg_number)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Pojazd o tym numerze rejestracyjnym już istnieje w bazie.")
        return reg_number

    def clean_production_year(self):
        year = self.cleaned_data['production_year']
        max_year = date.today().year + 1
        if year < 1900 or year > max_year:
            raise forms.ValidationError(f"Rok produkcji musi mieścić się w przedziale 1900-{max_year}.")
        return year

    def clean_mileage(self):
        mileage = self.cleaned_data['mileage']
        if mileage < 0:
            raise forms.ValidationError("Przebieg nie może być liczbą ujemną.")
        return mileage

class ServiceLogForm(forms.ModelForm):
    class Meta:
        model = ServiceLog
        fields = ['service_date', 'description', 'cost']
        widgets = {
            'service_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 
                                                    'placeholder': 'Opisz wykonane prace serwisowe lub przegląd...'}),
            'cost': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': 'np. 450.00'}),
        }

    def clean_cost(self):
        cost = self.cleaned_data['cost']
        if cost < Decimal('0.00'):
            raise forms.ValidationError('Koszt serwisu nie może być liczbą ujemną.')
        return cost


class ServiceFinishForm(forms.Form):
    description = forms.CharField(
        required=False,
        label='Opis wykonanych prac (opcjonalnie)',
        help_text='Pozostaw puste, aby zapisać domyślny wpis „Zakończenie serwisu”.',
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'np. Wymiana oleju i klocków hamulcowych...',
        }),
    )
    cost = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.00'),
        label='Koszt (PLN, opcjonalnie)',
        help_text='Pozostaw puste, aby zapisać 0,00 zł.',
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'placeholder': '0.00',
        }),
    )

class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = [
            'vehicle',
            'purpose',
            'customer_name',
            'customer_email',
            'start_date',
            'end_date',
        ]
        widgets = {
            'vehicle': forms.Select(attrs={'class': 'form-select'}),
            'purpose': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'np. Spotkanie z klientem w Krakowie'
            }),
            'customer_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'np. Jan Kowalski'
            }),
            'customer_email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'np. jan.kowalski@firma.pl'
            }),
            'start_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control'
            }),
            'end_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control'
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        vehicle = cleaned_data.get('vehicle')
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')

        if vehicle and vehicle.status == 'service':
            self.add_error(
                'vehicle',
                'Nie można zarezerwować pojazdu, który jest obecnie w serwisie.'
            )

        return cleaned_data