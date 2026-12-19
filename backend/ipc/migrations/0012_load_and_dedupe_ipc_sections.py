import csv
import os

from django.db import migrations
from django.db.models import Min


MISSING = 'Not specified'


def clean(text):
    """Fix text that was saved with the wrong encoding (e.g. "personâ€™s") and blank 'nan' cells."""
    text = (text or '').strip()
    if text.lower() in ('', 'nan', 'none'):
        return MISSING
    if 'â€' in text or 'Ã' in text:
        try:
            text = text.encode('cp1252').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            text = (text.replace('â€™', "'").replace('â€œ', '"').replace('â€\x9d', '"')
                        .replace('â€“', '-').replace('â€”', '-'))
    return text


def load_and_dedupe(apps, schema_editor):
    IPCSections = apps.get_model('ipc', 'IPCSections')

    # 1) Remove duplicate rows (the old loader script was run more than once)
    keep_ids = (
        IPCSections.objects.values('section_number')
        .order_by()
        .annotate(first_id=Min('id'))
        .values_list('first_id', flat=True)
    )
    IPCSections.objects.exclude(id__in=list(keep_ids)).delete()

    # 2) Load any sections missing from the table (e.g. a fresh database on deploy)
    csv_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        'ipc_sections.csv',
    )
    if not os.path.exists(csv_path):
        return

    existing = set(IPCSections.objects.values_list('section_number', flat=True))
    new_rows = []
    with open(csv_path, encoding='utf-8', errors='ignore') as f:
        for row in csv.DictReader(f):
            number = (row.get('Section') or '').strip()
            if number and number not in existing:
                existing.add(number)
                new_rows.append(IPCSections(
                    section_number=number,
                    description=clean(row.get('Description')),
                    offense=clean(row.get('Offense')),
                    punishment=clean(row.get('Punishment')),
                ))
    IPCSections.objects.bulk_create(new_rows, batch_size=200)

    # 3) Clean rows that were loaded earlier
    for section in IPCSections.objects.all():
        fixed = {f: clean(getattr(section, f)) for f in ('description', 'offense', 'punishment')}
        if any(getattr(section, f) != v for f, v in fixed.items()):
            IPCSections.objects.filter(pk=section.pk).update(**fixed)


class Migration(migrations.Migration):

    dependencies = [
        ('ipc', '0011_answerlike_vote_type_questionlike_vote_type'),
    ]

    operations = [
        migrations.RunPython(load_and_dedupe, migrations.RunPython.noop),
    ]
