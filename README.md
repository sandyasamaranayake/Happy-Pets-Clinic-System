# Happy Pets Clinic System

## Run locally

From the repository folder in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5000`. Startup creates missing SQLite tables and safely adds planner columns to an existing database. To run that setup separately, use `.\.venv\Scripts\python.exe -m flask --app app init-db`.

Optional settings go in a `.env` file next to `app.py` (never commit it): `SECRET_KEY`, `GEMINI_API_KEY` for the AI Care Assistant, and `MAIL_USERNAME` / `MAIL_PASSWORD` for password-reset emails.

Startup also adds the demo accounts `doctor`, `staff` and `owner`, all with the password `1234`. Change these passwords before real use.

Public registration creates Pet Owner accounts only. Create privileged clinic accounts from PowerShell with `.\.venv\Scripts\python.exe -m flask --app app create-clinic-user --role Admin` (or `Doctor` / `Staff`); the command prompts for a username, name, and password.

## Vaccine and meal planner

Only clinic staff, doctors, and admins can open **Register New Pet** (`/register-pet`) and **Pet List** (`/pet-list`). Every new pet is linked to a Pet Owner account, and the planner finds pets by that **Owner ID**, the owner's NIC, name, or login username. New owners create their own account on the sign-up page before their pet is registered. An older database whose pets have only an owner NIC is linked to the matching accounts once, when it is upgraded; link any others in the pet list. In the pet list, search `#1` to see only the pets of Owner ID 1, and use the syringe button to open a pet's planner. A pet with vaccination or health records cannot be deleted; set it to Inactive instead. Pet owners can view only their own pets in **Vaccine Planner**.

The planner shows the age-based schedules supplied for dogs, cats, rabbits, ferrets, farm animals, and poultry. Due dates use the date of birth when it is known; otherwise they are estimates from the age in months at registration (30 days per month). Clinic staff can mark vaccine doses done and enter a next due date for repeat doses. In-app reminders show overdue vaccines and vaccines due within seven days when the planner is opened; email, SMS, and background notifications are not configured. Vaccine timing varies by location, product, animal, and clinical history: a veterinarian must confirm schedules, and local veterinary rules take precedence. Birds, monkeys, and unlisted animals display a veterinarian-review notice rather than an invented routine schedule. The meal panel gives general guidance and does not calculate clinical food portions.

**Download report (PDF)** on the planner saves the selected pet's details, vaccine schedule, vaccinations given, and meal plan. Pet owners can download reports for their own pets only. The report code is in `planner_report.py`; its bundled font supports English and Sinhala names.

## Health records and reports

**Health Records** (`/health-records`) shows a pet's full details, clinic visits with the doctor's notes, and vaccinations given. It uses the same owner search as the planner. Clinic staff, doctors, and admins can add and edit visits; pet owners can only read and download their own pets' records. A pet with health records cannot be deleted. **Reports** (`/reports`) lists an owner's pets with both PDF downloads. File attachments are not supported yet.

The planner stores pet profile data in `PetPlannerProfile` and administered doses in `VaccinationRecord`; it does not delete existing pet records when adding the owner-ID fields.
