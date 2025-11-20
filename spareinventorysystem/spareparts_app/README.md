# Spare Parts Inventory System (Flask + MySQL/XAMPP)

Spare parts inventory management with authentication, role-based access, suppliers, image uploads, stock/activity logs, and CSV reports. Built with Flask, PyMySQL, and Bootstrap 5 (Bootswatch Lux).

## Features
- **Dashboard**: totals, low-stock items (≤ 5)
- **Parts**: full CRUD, image upload/preview, supplier link, compatibility field
- **Conditions**: item condition enum with transitions and badges
- **Categories**: full CRUD
- **Suppliers**: full CRUD (name, contact, email, address)
- **Users**: admin/staff roles, hashed passwords
- **Role-based access**:
  - Admin: full access to all CRUD and exports; can set any condition with transition validation
  - Staff: can update quantities and add a stock note; can switch condition among Used / For Repair / Repaired (with limits)
- **Search/Filter/Sort**: search by part/supplier/category; filter by category and condition group; sortable columns
- **Low-stock highlighting**: quantity ≤ 5 shown in red
- **Stock logs**: records stock in/out with user, time, note (viewable by staff)
- **Activity logs**: login/logout and CRUD actions with colored badges (includes condition changes)
- **CSV exports**: inventory, low stock, category, stock logs (inventory and low-stock include condition)
- **UI**: Bootswatch Lux theme, Bootstrap Icons, show/hide password, consistent thumbnails with click-to-enlarge modal

## Requirements
- Python 3.10+
- XAMPP (MySQL running) or MySQL server
- pip packages from `requirements.txt` (uses PyMySQL)

## Setup
1. Create and activate virtual environment (Windows)
```
python -m venv .venv
.venv\Scripts\activate
```

2. Install dependencies
```
pip install -r spareparts_app/requirements.txt
```

3. Start MySQL (XAMPP Control Panel) and ensure phpMyAdmin is available at http://localhost/phpmyadmin

4. Initialize database
- Create database `spareparts_db` (or let the script create it)
- Import `spareparts_app/init_database.sql`

5. Environment config (optional)
Create a `.env` at project root or set env vars (defaults shown):
```
SECRET_KEY=dev_secret_key_change_me
MYSQL_HOST=127.0.0.1
MYSQL_USER=root
MYSQL_PASSWORD=
MYSQL_DB=spareparts_db
MYSQL_PORT=3306
```

6. Static uploads folder
- Ensure `spareparts_app/static/uploads/` exists (create if missing). This is where part images are stored.

7. Run the app
```
python spareparts_app/app.py
```
Open http://127.0.0.1:5000

Default logins:
- Admin: `admin` / `admin123`
- Staff: `staff` / `admin123`

## Folder Structure
```
spareparts_app/
  app.py
  config.py
  init_database.sql
  requirements.txt
  templates/
  static/
```

## Routes (high-level)
- `/login`, `/logout`, `/dashboard`
- Parts: `/parts`, `/parts/create`, `/parts/<id>/edit`, `/parts/<id>/delete`
- Categories: `/categories`, `/categories/create`, `/categories/<id>/edit`, `/categories/<id>/delete`
- Suppliers: `/suppliers`, `/suppliers/create`, `/suppliers/<id>/edit`, `/suppliers/<id>/delete`
- Users (admin only): `/users`, `/users/create`
- Stock Logs: `/logs` (staff can view)
- Activity Logs: `/activity`
- Reports (CSV):
  - Inventory: `/reports/inventory.csv`
  - Low Stock: `/reports/low-stock.csv`
  - By Category: `/reports/category.csv?category_id=<id>`
  - Stock Logs: `/reports/logs.csv`

## Item Condition
- Enum values (DB/API): `NEW`, `USED`, `REPAIRED`, `NEEDS_REPAIR`, `DEFECTIVE`, `CONDEMNED`
- Display labels: New, Used, Repaired, For Repair, Defective, Condemned
- Badge colors:
  - New: Green
  - Used: Yellow
  - Repaired: Teal
  - For Repair: Orange
  - Defective: Red
  - Condemned: Black
- Condition groups (list filter):
  - Operational: New, Used, Repaired
  - Attention: For Repair, Defective
  - Inactive: Condemned
- Allowed transitions (enforced server-side):
  - New → Used / For Repair / Defective / Condemned
  - Used → For Repair / Defective / Condemned
  - For Repair → Repaired / Defective / Condemned
  - Repaired → Used / For Repair / Defective / Condemned
  - Defective → For Repair / Condemned
  - Condemned → (terminal)

## Staff actions
- Edit Part allows staff to:
  - Update quantity (logs Stock IN/OUT with optional note)
  - Optionally change condition within: Used, For Repair, Repaired
- Staff cannot set Defective/Condemned or modify items already Defective/Condemned.

## Notes & Tips
- Uses PyMySQL for DB access (Windows-friendly)
- Adjust MySQL credentials via `.env` or `config.py`
- On first run, the app adds the `parts.condition` column automatically if missing (requires ALTER TABLE permission)
- If styles look outdated, hard-refresh the browser (Ctrl+F5)

## Image handling
- Uploads saved to `static/uploads/` with secure filenames
- Thumbnails shown as 56×56, `object-fit: cover`
- Click a thumbnail to open a larger preview modal

## Notes & Tips
- Uses PyMySQL for DB access (Windows-friendly)
- Adjust MySQL credentials via `.env` or `config.py`
- If styles look outdated, hard-refresh the browser (Ctrl+F5)
