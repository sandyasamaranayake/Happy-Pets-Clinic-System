# Happy Pets Clinic System

## Run locally

From the repository folder in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5000`. Startup creates missing SQLite tables and safely adds planner columns to an existing database. To run that setup separately, use `.\.venv\Scripts\python.exe -m flask --app app init-db`.

Public registration creates Pet Owner accounts only. Create privileged clinic accounts from PowerShell with `.\.venv\Scripts\python.exe -m flask --app app create-clinic-user --role Admin` (or `Doctor` / `Staff`); the command prompts for a username, name, and password.

## Vaccine and meal planner

Only clinic staff, doctors, and admins can register pets or open `/pets` to view the Pet Owner list and edit pet records. Search by **Owner ID, owner name or login username** in both the pet list and vaccine planner. Name searches show matching owners with their IDs, so staff can select the correct person when names are duplicated. Pet registration can link an existing Pet Owner account or create one inline with a unique username and password; each pet stores that account's user ID. Pet owners cannot open the register/list/edit routes; they can view only their own pets in **Vaccine Planner**.

The planner shows the age-based schedules supplied for dogs, cats, rabbits, ferrets, farm animals, and poultry. Calculated due dates are estimates from the age in months at registration (30 days per month). Clinic staff can mark vaccine doses done and enter a next due date for repeat doses. In-app reminders show overdue vaccines and vaccines due within seven days when the planner is opened; email, SMS, and background notifications are not configured. Vaccine timing varies by location, product, animal, and clinical history: a veterinarian must confirm schedules, and local veterinary rules take precedence. Birds, monkeys, and unlisted animals display a veterinarian-review notice rather than an invented routine schedule. The meal panel gives general guidance and does not calculate clinical food portions.

**Download report (PDF)** on the planner saves the selected pet's details, vaccine schedule, vaccinations given, and meal plan. Pet owners can download reports for their own pets only. The report code is in `planner_report.py`; its bundled font supports English and Sinhala names.

The planner stores pet profile data in `PetPlannerProfile` and administered doses in `VaccinationRecord`; it does not delete existing pet records when adding the owner-ID fields.