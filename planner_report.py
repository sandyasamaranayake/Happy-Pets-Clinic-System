"""PDF reports for one pet: the vaccine & meal plan, and the health record."""
from datetime import date
from pathlib import Path

from fpdf import FPDF, FontFace

# Noto Sans Sinhala covers English and Sinhala names (licence: static/fonts/OFL.txt).
FONT_DIR = Path(__file__).resolve().parent / 'static' / 'fonts'
FONT = 'NotoSinhala'

BLUE = (71, 120, 245)
NAVY = (29, 41, 59)
MUTED = (94, 108, 132)
BORDER = (214, 224, 238)
STRIPE = (247, 249, 252)
STATUS_COLORS = {
    'Completed': (8, 116, 74),
    'Due': (166, 75, 0),
    'Upcoming': (29, 78, 216),
    'Vet review': (75, 85, 99),
}


def format_date(value, missing='-'):
    return value.strftime('%d %b %Y') if value else missing


class PlannerReport(FPDF):
    def __init__(self, generated_on, title='Vaccine & Meal Plan Report'):
        super().__init__(format='A4')
        self.report_title = title
        self.generated_on = generated_on
        self.add_font(FONT, '', FONT_DIR / 'NotoSansSinhala-Regular.ttf')
        self.add_font(FONT, 'B', FONT_DIR / 'NotoSansSinhala-Bold.ttf')
        self.set_text_shaping(True)
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(True, margin=18)
        self.set_title(title)
        self.set_author('Happy Pets Clinic')

    def header(self):
        self.set_font(FONT, 'B', 15)
        self.set_text_color(*BLUE)
        self.cell(0, 8, 'Happy Pets Clinic', new_x='LMARGIN', new_y='NEXT')
        self.set_font(FONT, '', 10)
        self.set_text_color(*MUTED)
        self.cell(90, 6, self.report_title)
        self.cell(0, 6, f'Generated {format_date(self.generated_on)}', align='R',
                  new_x='LMARGIN', new_y='NEXT')
        self.set_draw_color(*BLUE)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(5)

    def footer(self):
        self.set_y(-13)
        self.set_font(FONT, '', 8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f'Page {self.page_no()} of {{nb}}', align='C')

    def section(self, title):
        # Keep a heading together with the start of its content.
        if self.will_page_break(30):
            self.add_page()
        self.ln(3)
        self.set_font(FONT, 'B', 12)
        self.set_text_color(*NAVY)
        self.cell(0, 8, title, new_x='LMARGIN', new_y='NEXT')

    def paragraph(self, text, size=9, color=MUTED):
        self.set_font(FONT, '', size)
        self.set_text_color(*color)
        self.multi_cell(0, 5, text, new_x='LMARGIN', new_y='NEXT')

    def data_table(self, headings, rows, widths, status_column=None):
        self.set_font(FONT, '', 9)
        self.set_text_color(*NAVY)
        self.set_draw_color(*BORDER)
        with self.table(
            col_widths=widths,
            text_align='LEFT',
            line_height=5,
            padding=1.2,
            headings_style=FontFace(emphasis='BOLD', color=(255, 255, 255), fill_color=BLUE),
            cell_fill_color=STRIPE,
            cell_fill_mode='ROWS',
        ) as table:
            table.row(headings)
            for values in rows:
                row = table.row()
                for index, value in enumerate(values):
                    style = None
                    if index == status_column:
                        style = FontFace(emphasis='BOLD', color=STATUS_COLORS.get(value, NAVY))
                    row.cell(str(value), style=style)

    def detail_table(self, rows):
        """Label/value pairs, two pairs per row."""
        self.set_font(FONT, '', 9)
        self.set_text_color(*NAVY)
        self.set_draw_color(*BORDER)
        label = FontFace(emphasis='BOLD', color=MUTED, fill_color=STRIPE)
        with self.table(
            col_widths=(28, 62, 32, 58), text_align='LEFT', line_height=5,
            padding=1.2, first_row_as_headings=False,
        ) as table:
            for values in rows:
                row = table.row()
                for index, value in enumerate(values):
                    row.cell(str(value), style=label if index % 2 == 0 else None)


def build_planner_report(pet, age_months, schedule, schedule_note, records,
                         vaccine_names, meal_plan, generated_on=None):
    """Return the report as PDF bytes."""
    profile = pet.planner_profile
    owner = pet.owner
    pdf = PlannerReport(generated_on or date.today())
    pdf.add_page()

    pdf.section('Pet and owner')
    pdf.detail_table([
        ('Pet', pet.name, 'Owner', owner.name if owner else pet.owner_name),
        ('Pet ID', f'#{pet.id}', 'Owner ID', f'#{pet.owner_id}' if pet.owner_id else '-'),
        ('Species', pet.species, 'Phone', (owner.phone if owner else pet.owner_phone) or '-'),
        ('Breed', pet.breed or '-', 'Weight',
         f'{profile.weight_kg:.1f} kg' if profile and profile.weight_kg else 'Not recorded'),
        ('Age', f'{age_months} months', 'Temperature',
         f'{profile.temperature_c:.1f} °C' if profile and profile.temperature_c else 'Not recorded'),
        ('Sex', (profile.sex if profile else None) or 'Not recorded', 'Next vet visit',
         format_date(profile.next_vet_visit if profile else None, 'Not recorded')),
    ])

    pdf.section('Vaccine schedule (based on age)')
    if schedule:
        rows = []
        for item in schedule:
            record = item['record']
            if item['scheduled_on']:
                next_due = format_date(item['scheduled_on'])
                if record and item['next_status'] == 'Due':
                    next_due += ' (due now)'
            else:
                next_due = '-' if record else 'Set by veterinarian'
            rows.append((
                item['name'], item['due_age'],
                format_date(record.administered_on if record else None),
                next_due, item['status'],
            ))
        pdf.data_table(
            ('Vaccine', 'Due age', 'Last given', 'Next due', 'Status'),
            rows, (56, 46, 26, 30, 22), status_column=4,
        )
    else:
        pdf.paragraph(schedule_note)

    pdf.section('Vaccinations given')
    if records:
        pdf.data_table(
            ('Date given', 'Vaccine', 'Recorded by'),
            [(
                format_date(record.administered_on),
                vaccine_names.get(record.vaccine_code, record.vaccine_code),
                record.recorded_by.name if record.recorded_by else '-',
            ) for record in records],
            (32, 94, 54),
        )
    else:
        pdf.paragraph('No vaccinations have been recorded yet.')

    pdf.section('Recommended meal plan')
    pdf.data_table(
        ('Item', 'Recommendation'),
        [
            ('Life stage', meal_plan['life_stage']),
            ('Daily meals', meal_plan['daily_meals']),
            ('Food type', meal_plan['food_type']),
            ('Portion guide', meal_plan['portion_guide']),
            ('Water', meal_plan['water']),
        ],
        (40, 140),
    )

    pdf.ln(5)
    pdf.paragraph(
        'Dates are estimates based on the age recorded at the clinic, and the meal plan is '
        'general guidance. Please confirm vaccines, dates and food portions with your veterinarian.',
        size=8,
    )
    return bytes(pdf.output())


def build_health_report(details, visits, note_fields, vaccinations, vaccine_names, generated_on=None):
    """Return the health record as PDF bytes. details is a list of (label, value)."""
    pdf = PlannerReport(generated_on or date.today(), 'Health Record')
    pdf.add_page()

    pdf.section('Pet and owner')
    cells = [(label, str(value or '-')) for label, value in details]
    if len(cells) % 2:
        cells.append(('', ''))
    pdf.detail_table([left + right for left, right in zip(cells[::2], cells[1::2])])

    pdf.section("Clinic visits and doctor's notes")
    if not visits:
        pdf.paragraph('No clinic visits have been recorded yet.')
    for visit in visits:
        if pdf.will_page_break(25):
            pdf.add_page()
        pdf.set_font(FONT, 'B', 10)
        pdf.set_text_color(*BLUE)
        pdf.multi_cell(0, 6, f'{format_date(visit.visited_on)} - {visit.reason}', new_x='LMARGIN', new_y='NEXT')
        for field, label in note_fields:
            if getattr(visit, field):
                pdf.paragraph(label, size=8)
                pdf.paragraph(getattr(visit, field), color=NAVY)
        pdf.paragraph(f"Recorded by {visit.recorded_by.name if visit.recorded_by else '-'}", size=8)
        pdf.ln(3)

    pdf.section('Vaccinations given')
    if vaccinations:
        pdf.data_table(
            ('Date given', 'Vaccine', 'Recorded by'),
            [(
                format_date(record.administered_on),
                vaccine_names.get(record.vaccine_code, record.vaccine_code),
                record.recorded_by.name if record.recorded_by else '-',
            ) for record in vaccinations],
            (32, 94, 54),
        )
    else:
        pdf.paragraph('No vaccinations have been recorded yet.')
    return bytes(pdf.output())
