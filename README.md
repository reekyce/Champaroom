# Chomparoom – Room Rental Management System

A web-based **Room Rental Management System** developed using Python Flask and Supabase PostgreSQL. Chomparoom helps room rental businesses manage rooms, tenants, bookings, payments, invoices, utilities, expenses, and financial records through a centralized management platform.

The system supports multiple operators, role-based access control, English and Khmer languages, light and dark themes, and responsive layouts for desktop, tablet, and mobile devices.

## Features

### 1. Dashboard
- View total rooms, available rooms, and occupied rooms.
- Monitor tenant and booking statistics.
- Track total income, expenses, and net profit.
- View financial performance and occupancy charts.
- Monitor important rental activities and notifications.

### 2. Room Management
- Add, edit, view, and delete room information.
- Manage room numbers, floors, rental prices, and room capacity.
- Track room availability and occupancy status.
- Search and filter rooms.
- Manage room information independently for each operator.

### 3. Tenant Management
- Register and manage tenant information.
- Store personal, contact, and identification details.
- View tenant rental history.
- Track tenant check-in and rental information.
- Search and filter tenant records.
- View tenant payment history.

### 4. Booking Management
- Create and manage room bookings.
- Track booking statuses:
  - Pending
  - Confirmed
  - Cancelled
  - Completed
- Manage tenant move-in information.
- Record actual move-in dates and initial meter readings.
- Prevent a tenant from renting multiple rooms simultaneously.
- Prevent multiple tenants from occupying the same room.

### 5. Room Transfer Management
- Transfer tenants from one room to another.
- Select available rooms for room transfers.
- Maintain room transfer history.
- Update room occupancy automatically.
- Apply rental price adjustments when transferring to a more expensive room.

### 6. Payment Management
- Record and manage tenant payments.
- Support USD and KHR currencies.
- Track paid, unpaid, partial, and overdue payments.
- View payment transactions and payment history.
- Manage rental billing methods.
- Support different early checkout billing policies.

### 7. Invoice Management
- Generate rental invoices.
- Generate downloadable PDF invoices.
- Generate payment receipts.
- Support multiple invoice templates:
  - Modern
  - Classic
  - Minimal
  - Premium
- Include business information and logos in invoices.
- Support USD and KHR payment QR codes.
- Track invoice payment status and due dates.

### 8. Water and Electricity Management
- Record water meter readings (m³).
- Record electricity meter readings (kWh).
- Calculate utility consumption automatically.
- Calculate water and electricity charges.
- Configure utility rates.
- Manage billing periods.
- View previous meter readings and utility usage.

### 9. Expense Management
- Record business expenses.
- Categorize and manage expenses.
- Track expense dates and amounts.
- Monitor business operating costs.
- Include expenses in financial reports.

### 10. Reports and Analytics
- Generate financial reports.
- Monitor income, expenses, and net profit.
- View room occupancy statistics.
- Analyze water and electricity consumption.
- Filter reports by date range.
- Review tenant payment history.
- Export report information where supported.

### 11. Notification Management
- Display system notifications.
- Monitor rental payment due dates.
- Notify operators about important rental activities.
- View unread notifications.
- Navigate directly to relevant management pages.

### 12. Telegram Integration

Connect a personal Telegram account with Chomparoom to receive automated system notifications directly through Telegram.

**Telegram Account Connection**
- Connect a personal Telegram account.
- Generate a secure Telegram connection link.
- Verify the Telegram account through the Chomparoom bot.
- Automatically complete the connection process.
- Display Telegram connection status.
- Display the connected Telegram username.
- Display the account connection date.
- Manage personal notification connections.

**Telegram Account Information**

| Item | Details |
|---|---|
| Connection Type | Personal notification connection |
| Connection Status | Connected |
| Telegram Username | @reekyce |
| Connected Date | 14 December 2026, 04:26 AM |
| Telegram Bot | [@ChamparoomBot](https://t.me/ChamparoomBot) |

**How to Connect Telegram**

1. **Generate a Connection Link:** Click the Generate Connection Link button in Chomparoom.
2. **Open Telegram:** Open the Chomparoom Telegram bot using the generated link.
3. **Press Start:** Start the bot to receive an automatic verification code.
4. **Complete Verification:** Chomparoom verifies your Telegram account and establishes the connection.
5. **Connection Complete:** Your Telegram account is connected and ready to receive notifications.

**Automated Telegram Notifications**

Chomparoom sends automated notifications to the connected operator for the following activities:

- **Utility Room Entry:** Receive a Telegram notification when water or electricity meter readings are entered for a room.
- **Invoice Creation:** Receive a Telegram notification when an invoice is created and sent for a room.

These notifications help operators monitor utility records and invoice activities without constantly checking the web application.

**Telegram Bot:** [@ChamparoomBot](https://t.me/ChamparoomBot)

### 13. User and Permission Management
- Support Administrator and Operator roles.
- Implement role-based access control.
- Allow administrators to manage and monitor operators.
- Allow operators to manage their own business records.
- Restrict operators from accessing other operators' private records.
- Manage user accounts and profile information.

### 14. Profile Management
- View personal account information.
- Update profile details.
- Upload and change profile pictures.
- Change account passwords.
- View account creation date and user role.

### 15. System Settings
- Configure application date and time settings.
- Manage system preferences.
- Configure notification integrations.
- View application information.

### 16. Language and Appearance
- English and Khmer language support.
- Light and dark themes.
- Responsive user interface.
- Bootstrap 5.3 design.
- Consistent application navigation and layout.

## Technologies Used

| Category | Technology |
|---|---|
| Programming Language | Python |
| Backend Framework | Flask |
| Database | Supabase PostgreSQL |
| ORM | Flask-SQLAlchemy |
| Database Migration | Flask-Migrate |
| Authentication | Flask-Login |
| Form Handling | Flask-WTF |
| Form Validation | WTForms |
| Database Driver | psycopg2-binary |
| Frontend | HTML5 |
| Styling | CSS3 |
| JavaScript | JavaScript |
| UI Framework | Bootstrap 5.3 |
| Icons | Bootstrap Icons |
| PDF Generation | WeasyPrint |
| Database Management | Supabase Dashboard |
| Version Control | Git and GitHub |

## System Architecture

Chomparoom follows an MVC-inspired architecture with a service layer to separate application responsibilities.

```text
Presentation Layer
       |
       v
Routes / Controllers
       |
       v
Service Layer
       |
       v
Models / ORM
       |
       v
Supabase PostgreSQL
```

- **Presentation Layer:** HTML, CSS, JavaScript, and Bootstrap.
- **Routes / Controllers:** Handle HTTP requests, authentication, and application navigation.
- **Service Layer:** Contains business logic and application operations.
- **Models / ORM:** Manage database entities and relationships using Flask-SQLAlchemy.
- **Database:** Supabase PostgreSQL stores application information.

## Project Structure

```text
Chomparoom/
│
├── app/
│   ├── models/
│   │
│   ├── routes/
│   │
│   ├── forms/
│   │
│   ├── services/
│   │
│   ├── templates/
│   │
│   ├── static/
│   │   ├── css/
│   │   ├── js/
│   │   ├── images/
│   │   └── uploads/
│   │
│   └── __init__.py
│
├── migrations/
│
├── tests/
│
├── config.py
├── run.py
├── requirements.txt
├── .env
├── .gitignore
└── README.md
```

## Installation and Setup

### 1. Clone the Repository

```bash
git clone https://github.com/reekyce/Chomparoom.git
```

### 2. Navigate to the Project Directory

```bash
cd Chomparoom
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

### 4. Activate the Virtual Environment

Windows PowerShell:

```powershell
venv\Scripts\Activate
```

### 5. Install Dependencies

```bash
pip install -r requirements.txt
```

### 6. Create and Configure the Supabase Database

Chomparoom uses Supabase PostgreSQL as its cloud database.

1. Visit [Supabase](https://supabase.com/).
2. Create an account or sign in.
3. Create a new project.
4. Enter your project name and database password.
5. Select a region close to your application users.
6. Wait for the database to finish provisioning.
7. Open **Project Settings → Database**.
8. Find your PostgreSQL connection information.

Supabase automatically creates a PostgreSQL database when you create a project. No manual database creation is required.

### 7. Configure Environment Variables

Create a `.env` file in the project root directory.

```env
SECRET_KEY=your_secret_key

DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@YOUR_HOST:5432/postgres
```

Replace the example values with your actual Supabase PostgreSQL connection details.

**Important:**
- Keep your database password private.
- Never upload your `.env` file to GitHub.
- Add `.env` to your `.gitignore` file.
- Use the appropriate Supabase connection method for your deployment environment.

### 8. Initialize the Database

Run the database migrations:

```bash
flask db upgrade
```

This applies the existing database migration scripts to your Supabase PostgreSQL database.

### 9. Run the Application

```bash
python run.py
```

Open your browser and visit:

```text
http://127.0.0.1:5000
```

## User Roles and Permissions

| Role | Permissions |
|---|---|
| Administrator | Manages operators and monitors the entire system. |
| Operator | Manages their own rooms, tenants, bookings, payments, invoices, utilities, and expenses. |

### Administrator
- Manage operator accounts.
- View system-wide information.
- Monitor business activities.
- Access records across operators.
- Manage administrative functions.

### Operator
- Manage personal business records.
- Manage rooms and tenants.
- Create and manage bookings.
- Record payments and generate invoices.
- Manage water and electricity readings.
- Manage expenses and financial reports.
- Configure personal notification settings.
- Connect Telegram to receive system notifications.

## Database Rules

- Each operator can use their own room numbers.
- Room numbers must be unique within the same operator.
- Tenant identification numbers must be unique within the same operator.
- Different operators can use the same room number or tenant identification number.
- One tenant can rent only one room at a time.
- One room can only be occupied by one tenant at a time.
- Operators can only manage their own business records.
- Administrators can monitor records across all operators.
- Room occupancy is determined by actual move-in information.

## Security

Chomparoom implements several security measures:

- Password hashing.
- Environment-based configuration.
- Role-based access control.
- Operator-level data isolation.
- CSRF protection.
- Login authentication using Flask-Login.
- Server-side form validation.
- Protected application routes.

## Project Objectives

The main objectives of Chomparoom are:

1. To simplify room rental business operations.
2. To reduce manual paperwork and administrative tasks.
3. To improve the accuracy of tenant and rental information.
4. To automate rental payment and invoice management.
5. To calculate water and electricity consumption and charges.
6. To improve financial monitoring and reporting.
7. To provide secure access for administrators and operators.
8. To improve the overall efficiency of room rental management.

## Author

**Dara**

Room Rental Management System

Developed as an academic project at Norton University.

## Repository

GitHub: [https://github.com/reekyce/Chomparoom](https://github.com/reekyce/Chomparoom)

---

**Chomparoom – Simplifying Room Rental Management.**
