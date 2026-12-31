from django import forms
from django.core.exceptions import ValidationError


MAX_CSV_UPLOAD_SIZE = 2 * 1024 * 1024


class CSVValidationUploadForm(forms.Form):
    csv_file = forms.FileField(
        label='Equipment CSV file',
        help_text='Upload a .csv file. Maximum size: 2 MiB.',
        widget=forms.FileInput(attrs={
            'class': 'form-input',
            'accept': '.csv,text/csv',
        }),
    )

    def clean_csv_file(self):
        uploaded_file = self.cleaned_data['csv_file']
        if not uploaded_file.name.lower().endswith('.csv'):
            raise ValidationError('Upload a file with the .csv extension.')
        if uploaded_file.size > MAX_CSV_UPLOAD_SIZE:
            raise ValidationError('CSV files must be no larger than 2 MiB.')
        return uploaded_file
