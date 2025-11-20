from flask import Flask, render_template, redirect, url_for, request, flash, session, send_from_directory
import pymysql
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime
from io import StringIO
import csv
import os

app = Flask(__name__)
app.config.from_object('config.DevConfig')
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}

def get_conn():
    return pymysql.connect(
        host=app.config.get('MYSQL_HOST', '127.0.0.1'),
        user=app.config.get('MYSQL_USER', 'root'),
        password=app.config.get('MYSQL_PASSWORD', ''),
        db=app.config.get('MYSQL_DB', 'spareparts_db'),
        port=app.config.get('MYSQL_PORT', 3306),
        cursorclass=pymysql.cursors.DictCursor,
        charset='utf8mb4',
        autocommit=False,
    )

LOW_STOCK_THRESHOLD = 5

# ---------- Simple schema ensure (idempotent) ----------
def ensure_schema():
    try:
        conn = get_conn(); cur = conn.cursor()
        # Ensure parts.condition column exists
        cur.execute("""
            SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'parts' AND COLUMN_NAME = 'condition'
        """)
        row = cur.fetchone()
        if not row or int(row.get('cnt', 0)) == 0:
            cur.execute(
                """
                ALTER TABLE parts 
                ADD COLUMN `condition` ENUM('NEW','USED','REPAIRED','NEEDS_REPAIR','DEFECTIVE','CONDEMNED') 
                NOT NULL DEFAULT 'NEW' AFTER compatibility
                """
            )
            conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        try:
            cur.close(); conn.close()
        except Exception:
            pass

# ---------- Activity helper ----------
def log_activity(user_id, action, entity=None, entity_id=None, details=None):
    try:
        conn = get_conn(); cur = conn.cursor()
        cur.execute(
            "INSERT INTO activity_logs (user_id, action, entity, entity_id, details) VALUES (%s,%s,%s,%s,%s)",
            (user_id, action, entity, entity_id, details)
        )
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        try:
            cur.close(); conn.close()
        except Exception:
            pass

# ---------- Auth gate ----------
@app.before_request
def require_login():
    allowed = {'login', 'static'}
    if request.endpoint in allowed or request.path.startswith('/static/'):
        return
    if not session.get('user_id'):
        return redirect(url_for('login'))

# Ensure schema once at import time
ensure_schema()

# ---------- Auth (optional) ----------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('user_id'):
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE username=%s", (username,))
        user = cur.fetchone()
        cur.close()
        conn.close()
        if user:
            # Determine role even if the DB row predates the role column
            role = user.get('role') if isinstance(user, dict) else None
            if not role:
                role = 'admin' if user.get('username') == 'admin' else 'staff'
            try:
                if check_password_hash(user['password_hash'], password):
                    session['user_id'] = user['id']
                    session['username'] = user['username']
                    session['role'] = role
                    log_activity(user['id'], 'login', 'user', user['id'], 'User logged in')
                    flash('Logged in successfully', 'success')
                    return redirect(url_for('dashboard'))
            except TypeError:
                # Legacy/unknown hash format (e.g., from seed SQL). If user enters default password, migrate and log in.
                if password == 'admin123':
                    new_hash = generate_password_hash(password)
                    conn = get_conn()
                    cur = conn.cursor()
                    try:
                        cur.execute("UPDATE users SET password_hash=%s WHERE id=%s", (new_hash, user['id']))
                        conn.commit()
                        session['user_id'] = user['id']
                        session['username'] = user['username']
                        # reuse inferred role
                        session['role'] = role
                        log_activity(user['id'], 'login', 'user', user['id'], 'User logged in (migrated)')
                        flash('Logged in and password format updated', 'success')
                        return redirect(url_for('dashboard'))
                    except Exception:
                        conn.rollback()
                    finally:
                        cur.close()
                        conn.close()
        flash('Invalid credentials', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    # log logout before clearing session
    if session.get('user_id'):
        log_activity(session.get('user_id'), 'logout', 'user', session.get('user_id'), 'User logged out')
    session.clear()
    flash('Logged out', 'info')
    return redirect(url_for('login'))

# ---------- Dashboard ----------
@app.route('/')
@app.route('/dashboard')
def dashboard():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) AS total_parts FROM parts")
    total_parts = cur.fetchone()['total_parts']

    cur.execute("SELECT COUNT(*) AS low_stock_count FROM parts WHERE quantity <= %s", (LOW_STOCK_THRESHOLD,))
    low_stock_count = cur.fetchone()['low_stock_count']

    cur.execute("SELECT COUNT(*) AS total_categories FROM categories")
    total_categories = cur.fetchone()['total_categories']

    cur.close()
    conn.close()

    return render_template('dashboard.html',
                           total_parts=total_parts,
                           low_stock_count=low_stock_count,
                           total_categories=total_categories,
                           low_stock_threshold=LOW_STOCK_THRESHOLD)

# ---------- Categories CRUD ----------
@app.route('/categories')
def categories_list():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM categories ORDER BY name")
    categories = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('categories/list.html', categories=categories)

@app.route('/categories/create', methods=['GET', 'POST'])
def categories_create():
    if request.method == 'POST':
        name = request.form.get('name')
        if not name:
            flash('Category name is required', 'danger')
            return redirect(url_for('categories_create'))
        conn = get_conn()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO categories (name) VALUES (%s)", (name,))
            conn.commit()
            flash('Category added', 'success')
            return redirect(url_for('categories_list'))
        except Exception as e:
            conn.rollback()
            flash('Error adding category: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
    return render_template('categories/form.html', category=None)

@app.route('/categories/<int:category_id>/edit', methods=['GET', 'POST'])
def categories_edit(category_id):
    conn = get_conn()
    cur = conn.cursor()
    if request.method == 'POST':
        name = request.form.get('name')
        if not name:
            flash('Category name is required', 'danger')
            return redirect(url_for('categories_edit', category_id=category_id))
        try:
            cur.execute("UPDATE categories SET name=%s WHERE id=%s", (name, category_id))
            conn.commit()
            flash('Category updated', 'success')
            return redirect(url_for('categories_list'))
        except Exception as e:
            conn.rollback()
            flash('Error updating category: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
    else:
        cur.execute("SELECT * FROM categories WHERE id=%s", (category_id,))
        category = cur.fetchone()
        cur.close()
        conn.close()
        if not category:
            flash('Category not found', 'warning')
            return redirect(url_for('categories_list'))
        return render_template('categories/form.html', category=category)

@app.route('/categories/<int:category_id>/delete', methods=['POST'])
def categories_delete(category_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM categories WHERE id=%s", (category_id,))
        conn.commit()
        flash('Category deleted', 'info')
    except Exception as e:
        conn.rollback()
        flash('Error deleting category: ' + str(e), 'danger')
    finally:
        cur.close()
        conn.close()
    return redirect(url_for('categories_list'))

# ---------- Parts CRUD ----------
@app.route('/parts')
def parts_list():
    search = request.args.get('search', '').strip()
    category = request.args.get('category', '').strip()
    condition_group = request.args.get('cond', '').strip()
    sort = request.args.get('sort', 'added_date')
    direction = request.args.get('dir', 'desc')

    query = "SELECT p.*, c.name AS category_name FROM parts p LEFT JOIN categories c ON p.category_id=c.id WHERE 1=1"
    params = []
    if search:
        query += " AND (p.part_name LIKE %s OR p.supplier_name LIKE %s OR c.name LIKE %s)"
        like = f"%{search}%"
        params.extend([like, like, like])
    if category:
        query += " AND c.name = %s"
        params.append(category)

    # Condition group filter
    if condition_group in ('operational','attention','inactive'):
        cond_map = {
            'operational': ('NEW','USED','REPAIRED'),
            'attention': ('NEEDS_REPAIR','DEFECTIVE'),
            'inactive': ('CONDEMNED',),
        }
        conds = cond_map[condition_group]
        placeholders = ','.join(['%s'] * len(conds))
        query += f" AND p.`condition` IN ({placeholders})"
        params.extend(list(conds))

    sort_map = {
        'part_name': 'p.part_name',
        'price': 'p.price',
        'quantity': 'p.quantity',
        'added_date': 'p.added_date'
    }
    sort_col = sort_map.get(sort, 'p.added_date')
    dir_sql = 'ASC' if direction.lower() == 'asc' else 'DESC'
    query += f" ORDER BY {sort_col} {dir_sql}"

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(query, tuple(params))
    parts = cur.fetchall()

    cur.execute("SELECT name FROM categories ORDER BY name")
    categories = [r['name'] for r in cur.fetchall()]
    cur.close()
    conn.close()

    return render_template('parts/list.html', parts=parts, categories=categories, search=search, selected_category=category, selected_condition_group=condition_group, low_stock_threshold=LOW_STOCK_THRESHOLD, sort=sort, direction=direction)

@app.route('/parts/create', methods=['GET', 'POST'])
def parts_create():
    if session.get('role') != 'admin':
        flash('Only admin can add parts', 'warning')
        return redirect(url_for('parts_list'))
    conn = get_conn()
    cur = conn.cursor()
    if request.method == 'POST':
        part_name = request.form.get('part_name')
        category_name = request.form.get('category')
        compatibility = request.form.get('compatibility') or None
        condition_value = request.form.get('condition') or 'NEW'
        quantity = request.form.get('quantity')
        price = request.form.get('price')
        supplier_name = request.form.get('supplier_name')
        supplier_contact = request.form.get('supplier_contact') or None
        supplier_select = request.form.get('supplier_select') or None

        image_file = request.files.get('image')
        image_filename = None
        if image_file and image_file.filename:
            ext = os.path.splitext(image_file.filename)[1].lower()
            if ext in ALLOWED_IMAGE_EXTENSIONS:
                safe_name = secure_filename(f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}_{image_file.filename}")
                save_path = os.path.join(app.config['UPLOAD_FOLDER'], safe_name)
                image_file.save(save_path)
                image_filename = safe_name

        if not part_name or not category_name or not quantity or not price:
            flash('part_name, category, quantity, and price are required', 'danger')
            return redirect(url_for('parts_create'))

        # Validate condition enum
        allowed_conditions = {'NEW','USED','REPAIRED','NEEDS_REPAIR','DEFECTIVE','CONDEMNED'}
        if condition_value not in allowed_conditions:
            flash('Invalid condition value', 'danger')
            return redirect(url_for('parts_create'))

        cur.execute("SELECT id FROM categories WHERE name=%s", (category_name,))
        cat_row = cur.fetchone()
        if not cat_row:
            flash('Selected category does not exist', 'danger')
            return redirect(url_for('parts_create'))

        supplier_id = None
        if supplier_select:
            cur.execute("SELECT * FROM suppliers WHERE name=%s", (supplier_select,))
            srow = cur.fetchone()
            if srow:
                supplier_id = srow['id']
                # if no manual inputs, mirror from supplier
                if not supplier_name:
                    supplier_name = srow['name']
                if not supplier_contact:
                    supplier_contact = srow['contact']

        try:
            cur.execute(
                "INSERT INTO parts (part_name, category_id, supplier_id, supplier_name, supplier_contact, quantity, price, compatibility, `condition`, image_filename) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (part_name, cat_row['id'], supplier_id, supplier_name, supplier_contact, int(quantity), float(price), compatibility, condition_value, image_filename)
            )
            conn.commit()
            new_id = cur.lastrowid
            log_activity(session.get('user_id'), 'add', 'part', new_id, f"Added {part_name}")
            flash('Part added', 'success')
            return redirect(url_for('parts_list'))
        except Exception as e:
            conn.rollback()
            flash('Error adding part: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
    else:
        cur.execute("SELECT name FROM categories ORDER BY name")
        categories = [r['name'] for r in cur.fetchall()]
        cur.execute("SELECT name FROM suppliers ORDER BY name")
        suppliers = [r['name'] for r in cur.fetchall()]
        cur.close()
        conn.close()
        return render_template('parts/form.html', part=None, categories=categories, suppliers=suppliers)

@app.route('/parts/<int:part_id>/edit', methods=['GET', 'POST'])
def parts_edit(part_id):
    conn = get_conn()
    cur = conn.cursor()
    if request.method == 'POST':
        # Staff can update quantity only
        if session.get('role') == 'staff':
            quantity = request.form.get('quantity')
            note = (request.form.get('note') or 'Staff update').strip()
            requested_condition = request.form.get('condition') or None
            # fetch current state
            cur.execute("SELECT quantity, `condition` FROM parts WHERE id=%s", (part_id,))
            row = cur.fetchone()
            old_qty = int(row['quantity']) if row else 0
            old_condition = row['condition'] if row else 'NEW'
            new_qty = int(quantity)
            delta = new_qty - old_qty

            # Validate staff condition changes: only within {USED, NEEDS_REPAIR, REPAIRED}, cannot touch DEFECTIVE/CONDEMNED
            allowed_staff_conditions = {'USED','NEEDS_REPAIR','REPAIRED'}
            new_condition = old_condition
            if requested_condition:
                if old_condition in {'CONDEMNED','DEFECTIVE'}:
                    flash('Cannot change condition from terminal/defective state as staff', 'danger')
                    cur.close(); conn.close()
                    return redirect(url_for('parts_list'))
                if requested_condition not in allowed_staff_conditions:
                    flash('Invalid condition selection for staff', 'danger')
                    cur.close(); conn.close()
                    return redirect(url_for('parts_list'))
                # allow transitions within allowed set and from NEW into allowed set
                if old_condition not in allowed_staff_conditions and old_condition != 'NEW' and requested_condition != old_condition:
                    flash('Condition change not permitted for staff', 'danger')
                    cur.close(); conn.close()
                    return redirect(url_for('parts_list'))
                new_condition = requested_condition

            try:
                # Update quantity and possibly condition
                if new_condition == old_condition:
                    cur.execute("UPDATE parts SET quantity=%s WHERE id=%s", (new_qty, part_id))
                else:
                    cur.execute("UPDATE parts SET quantity=%s, `condition`=%s WHERE id=%s", (new_qty, new_condition, part_id))

                # insert stock log
                if delta != 0:
                    cur.execute(
                        "INSERT INTO stock_logs (part_id, user_id, change_type, quantity_change, note) VALUES (%s,%s,%s,%s,%s)",
                        (part_id, session.get('user_id'), 'in' if delta>0 else 'out', abs(delta), note or 'Staff update')
                    )
                # activity log
                details = f"delta {delta}"
                if new_condition != old_condition:
                    details += f"; condition {old_condition} -> {new_condition}"
                log_activity(session.get('user_id'), 'update_stock', 'part', part_id, details)
                conn.commit()
                flash('Updates saved', 'success')
            except Exception as e:
                conn.rollback()
                flash('Error saving changes: ' + str(e), 'danger')
            finally:
                cur.close()
                conn.close()
            return redirect(url_for('parts_list'))

        # Admin/full edit path
        part_name = request.form.get('part_name')
        category_name = request.form.get('category')
        compatibility = request.form.get('compatibility') or None
        condition_value = request.form.get('condition')
        quantity = request.form.get('quantity')
        price = request.form.get('price')
        supplier_name = request.form.get('supplier_name')
        supplier_contact = request.form.get('supplier_contact') or None
        supplier_select = request.form.get('supplier_select') or None
        image_file = request.files.get('image')
        image_filename = None

        # Category id
        cur.execute("SELECT id FROM categories WHERE name=%s", (category_name,))
        cat_row = cur.fetchone()
        if not cat_row:
            flash('Selected category does not exist', 'danger')
            cur.close(); conn.close()
            return redirect(url_for('parts_edit', part_id=part_id))

        # Supplier id (optional)
        supplier_id = None
        if supplier_select:
            cur.execute("SELECT * FROM suppliers WHERE name=%s", (supplier_select,))
            srow = cur.fetchone()
            if srow:
                supplier_id = srow['id']
                if not supplier_name:
                    supplier_name = srow['name']
                if not supplier_contact:
                    supplier_contact = srow['contact']

        # Image save
        if image_file and image_file.filename:
            ext = os.path.splitext(image_file.filename)[1].lower()
            if ext in ALLOWED_IMAGE_EXTENSIONS:
                safe_name = secure_filename(f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}_{image_file.filename}")
                save_path = os.path.join(app.config['UPLOAD_FOLDER'], safe_name)
                image_file.save(save_path)
                image_filename = safe_name

        try:
            # compute delta for logs
            cur.execute("SELECT quantity, `condition` FROM parts WHERE id=%s", (part_id,))
            row = cur.fetchone()
            old_qty = int(row['quantity']) if row else 0
            old_condition = row['condition'] if row else 'NEW'

            # Validate condition transition
            allowed_conditions = {'NEW','USED','REPAIRED','NEEDS_REPAIR','DEFECTIVE','CONDEMNED'}
            if condition_value not in allowed_conditions:
                flash('Invalid condition value', 'danger')
                return redirect(url_for('parts_edit', part_id=part_id))

            allowed_transitions = {
                'NEW': {'USED','NEEDS_REPAIR','DEFECTIVE','CONDEMNED'},
                'USED': {'NEEDS_REPAIR','DEFECTIVE','CONDEMNED'},
                'NEEDS_REPAIR': {'REPAIRED','DEFECTIVE','CONDEMNED'},
                'REPAIRED': {'USED','NEEDS_REPAIR','DEFECTIVE','CONDEMNED'},
                'DEFECTIVE': {'NEEDS_REPAIR','CONDEMNED'},
                'CONDEMNED': set(),
            }
            if old_condition == condition_value:
                pass
            elif condition_value not in allowed_transitions.get(old_condition, set()):
                flash(f'Invalid transition from {old_condition} to {condition_value}', 'danger')
                return redirect(url_for('parts_edit', part_id=part_id))

            cur.execute(
                "UPDATE parts SET part_name=%s, category_id=%s, supplier_id=%s, compatibility=%s, `condition`=%s, quantity=%s, price=%s, supplier_name=%s, supplier_contact=%s, image_filename=COALESCE(%s, image_filename) WHERE id=%s",
                (part_name, cat_row['id'], supplier_id, compatibility, condition_value, int(quantity), float(price), supplier_name, supplier_contact, image_filename, part_id)
            )
            new_qty = int(quantity)
            delta = new_qty - old_qty
            if delta != 0:
                cur.execute("INSERT INTO stock_logs (part_id, user_id, change_type, quantity_change, note) VALUES (%s,%s,%s,%s,%s)",
                            (part_id, session.get('user_id'), 'in' if delta>0 else 'out', abs(delta), 'Admin update'))
            # Log more detailed update
            details = 'Part updated'
            if old_condition != condition_value:
                details += f" (condition {old_condition} -> {condition_value})"
            log_activity(session.get('user_id'), 'edit', 'part', part_id, details)
            conn.commit()
            flash('Part updated', 'success')
            return redirect(url_for('parts_list'))
        except Exception as e:
            conn.rollback()
            flash('Error updating part: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
        return redirect(url_for('parts_list'))
    else:
        # GET: load form
        cur.execute("SELECT * FROM parts WHERE id=%s", (part_id,))
        part = cur.fetchone()
        if not part:
            cur.close()
            conn.close()
            flash('Part not found', 'warning')
            return redirect(url_for('parts_list'))
        # Fetch categories and suppliers for dropdowns
        cur.execute("SELECT name FROM categories ORDER BY name")
        categories = [r['name'] for r in cur.fetchall()]
        cur.execute("SELECT name FROM suppliers ORDER BY name")
        suppliers = [r['name'] for r in cur.fetchall()]
        cur.execute("SELECT name FROM categories WHERE id=%s", (part['category_id'],))
        current_category_row = cur.fetchone()
        selected_category_name = current_category_row['name'] if current_category_row else None
        cur.close()
        conn.close()
        return render_template('parts/form.html', part=part, categories=categories, suppliers=suppliers, selected_category_name=selected_category_name)

# ---------- Suppliers CRUD ----------
@app.route('/suppliers')
def suppliers_list():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM suppliers ORDER BY name")
    suppliers = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('suppliers/list.html', suppliers=suppliers)

@app.route('/suppliers/create', methods=['GET','POST'])
def suppliers_create():
    if session.get('role') != 'admin':
        flash('Only admin can add suppliers', 'warning')
        return redirect(url_for('suppliers_list'))
    if request.method == 'POST':
        name = request.form.get('name')
        contact = request.form.get('contact')
        email = request.form.get('email')
        address = request.form.get('address')
        if not name:
            flash('Supplier name is required', 'danger')
            return redirect(url_for('suppliers_create'))
        conn = get_conn()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO suppliers (name, contact, email, address) VALUES (%s,%s,%s,%s)", (name, contact, email, address))
            conn.commit()
            flash('Supplier added', 'success')
            return redirect(url_for('suppliers_list'))
        except Exception as e:
            conn.rollback()
            flash('Error adding supplier: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
    return render_template('suppliers/form.html', supplier=None)

@app.route('/suppliers/<int:supplier_id>/edit', methods=['GET','POST'])
def suppliers_edit(supplier_id):
    if session.get('role') != 'admin':
        flash('Only admin can edit suppliers', 'warning')
        return redirect(url_for('suppliers_list'))
    conn = get_conn()
    cur = conn.cursor()
    if request.method == 'POST':
        name = request.form.get('name')
        contact = request.form.get('contact')
        email = request.form.get('email')
        address = request.form.get('address')
        try:
            cur.execute("UPDATE suppliers SET name=%s, contact=%s, email=%s, address=%s WHERE id=%s", (name, contact, email, address, supplier_id))
            conn.commit()
            flash('Supplier updated', 'success')
            return redirect(url_for('suppliers_list'))
        except Exception as e:
            conn.rollback()
            flash('Error updating supplier: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
    else:
        cur.execute("SELECT * FROM suppliers WHERE id=%s", (supplier_id,))
        supplier = cur.fetchone()
        cur.close()
        conn.close()
        if not supplier:
            flash('Supplier not found', 'warning')
            return redirect(url_for('suppliers_list'))
        return render_template('suppliers/form.html', supplier=supplier)

@app.route('/suppliers/<int:supplier_id>/delete', methods=['POST'])
def suppliers_delete(supplier_id):
    if session.get('role') != 'admin':
        flash('Only admin can delete suppliers', 'warning')
        return redirect(url_for('suppliers_list'))
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM suppliers WHERE id=%s", (supplier_id,))
        conn.commit()
        flash('Supplier deleted', 'info')
    except Exception as e:
        conn.rollback()
        flash('Error deleting supplier: ' + str(e), 'danger')
    finally:
        cur.close()
        conn.close()
    return redirect(url_for('suppliers_list'))

# ---------- Reports (CSV) ----------
def csv_response(filename, rows, headers):
    si = StringIO()
    writer = csv.writer(si)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([r.get(h) if isinstance(r, dict) else r for h in headers])
    from flask import Response
    output = si.getvalue()
    return Response(output, mimetype='text/csv', headers={'Content-Disposition': f'attachment; filename="{filename}"'})

@app.route('/reports/low-stock.csv')
def report_low_stock():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT p.part_name, c.name AS category, p.`condition`, p.quantity, p.price FROM parts p LEFT JOIN categories c ON p.category_id=c.id WHERE p.quantity <= %s ORDER BY p.quantity ASC", (LOW_STOCK_THRESHOLD,))
    rows = cur.fetchall()
    cur.close(); conn.close()
    headers = ['part_name','category','condition','quantity','price']
    return csv_response('low_stock.csv', rows, headers)

@app.route('/reports/inventory.csv')
def report_inventory():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT p.part_name, c.name AS category, p.`condition`, p.quantity, p.price, p.supplier_name FROM parts p LEFT JOIN categories c ON p.category_id=c.id ORDER BY p.part_name")
    rows = cur.fetchall()
    cur.close(); conn.close()
    headers = ['part_name','category','condition','quantity','price','supplier_name']
    return csv_response('inventory.csv', rows, headers)

@app.route('/reports/category.csv')
def report_by_category():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT c.name AS category, COUNT(*) AS item_count, SUM(p.quantity) AS total_qty, SUM(p.price * p.quantity) AS total_value FROM parts p LEFT JOIN categories c ON p.category_id=c.id GROUP BY c.name ORDER BY c.name")
    rows = cur.fetchall()
    cur.close(); conn.close()
    headers = ['category','item_count','total_qty','total_value']
    return csv_response('by_category.csv', rows, headers)

# ---------- Stock Logs (view) ----------
@app.route('/logs')
def logs_list():
    search = request.args.get('search', '').strip()
    change_type = request.args.get('type', '').strip()
    query = (
        "SELECT l.created_at, l.change_type, l.quantity_change, l.note, "
        "p.part_name, u.username "
        "FROM stock_logs l "
        "LEFT JOIN parts p ON l.part_id=p.id "
        "LEFT JOIN users u ON l.user_id=u.id WHERE 1=1"
    )
    params = []
    if search:
        query += " AND (p.part_name LIKE %s OR u.username LIKE %s)"
        like = f"%{search}%"; params.extend([like, like])
    if change_type in ('in','out'):
        query += " AND l.change_type = %s"
        params.append(change_type)
    query += " ORDER BY l.created_at DESC LIMIT 200"  # show latest 200

    conn = get_conn(); cur = conn.cursor()
    cur.execute(query, tuple(params))
    logs = cur.fetchall()
    cur.close(); conn.close()
    return render_template('logs/list.html', logs=logs, search=search, selected_type=change_type)

@app.route('/reports/logs.csv')
def report_logs_csv():
    search = request.args.get('search', '').strip()
    change_type = request.args.get('type', '').strip()
    query = (
        "SELECT l.created_at, l.change_type, l.quantity_change, l.note, "
        "p.part_name, u.username "
        "FROM stock_logs l "
        "LEFT JOIN parts p ON l.part_id=p.id "
        "LEFT JOIN users u ON l.user_id=u.id WHERE 1=1"
    )
    params = []
    if search:
        query += " AND (p.part_name LIKE %s OR u.username LIKE %s)"
        like = f"%{search}%"; params.extend([like, like])
    if change_type in ('in','out'):
        query += " AND l.change_type = %s"; params.append(change_type)
    query += " ORDER BY l.created_at DESC"

    conn = get_conn(); cur = conn.cursor()
    cur.execute(query, tuple(params))
    rows = cur.fetchall()
    cur.close(); conn.close()
    headers = ['created_at','change_type','quantity_change','part_name','username','note']
    return csv_response('stock_logs.csv', rows, headers)

# ---------- Activity Logs (view) ----------
@app.route('/activity')
def activity_list():
    search = request.args.get('search', '').strip()
    action = request.args.get('action', '').strip()
    query = (
        "SELECT a.created_at, a.action, a.entity, a.entity_id, a.details, u.username, u.role "
        "FROM activity_logs a LEFT JOIN users u ON a.user_id=u.id WHERE 1=1"
    )
    params = []
    if search:
        query += " AND (u.username LIKE %s OR a.details LIKE %s OR a.entity LIKE %s)"
        like = f"%{search}%"; params.extend([like, like, like])
    if action:
        query += " AND a.action = %s"; params.append(action)
    query += " ORDER BY a.created_at DESC LIMIT 200"

    conn = get_conn(); cur = conn.cursor()
    cur.execute(query, tuple(params))
    rows = cur.fetchall()
    cur.close(); conn.close()
    return render_template('activity/list.html', logs=rows, search=search, selected_action=action)

@app.route('/parts/<int:part_id>/delete', methods=['POST'])
def parts_delete(part_id):
    if session.get('role') != 'admin':
        flash('Only admin can delete parts', 'warning')
        return redirect(url_for('parts_list'))
    conn = get_conn()
    cur = conn.cursor()
    try:
        # fetch name for readable log
        cur.execute("SELECT part_name FROM parts WHERE id=%s", (part_id,))
        prow = cur.fetchone()
        pname = prow['part_name'] if prow else None
        cur.execute("DELETE FROM parts WHERE id=%s", (part_id,))
        conn.commit()
        log_activity(session.get('user_id'), 'delete', 'part', part_id, f"Deleted {pname or ''}")
        flash('Part deleted', 'info')
    except Exception as e:
        conn.rollback()
        flash('Error deleting part: ' + str(e), 'danger')
    finally:
        cur.close()
        conn.close()
    return redirect(url_for('parts_list'))

# ---------- Users Management (Admin) ----------
@app.route('/users')
def users_list():
    if session.get('role') != 'admin':
        flash('Only admin can view users', 'warning')
        return redirect(url_for('dashboard'))
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, username, role, created_at FROM users ORDER BY created_at DESC")
    users = cur.fetchall()
    cur.close()
    conn.close()
    return render_template('users/list.html', users=users)

@app.route('/users/create', methods=['GET', 'POST'])
def users_create():
    if session.get('role') != 'admin':
        flash('Only admin can create users', 'warning')
        return redirect(url_for('users_list'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        role = request.form.get('role', 'staff')
        if not username or not password:
            flash('Username and password are required', 'danger')
            return redirect(url_for('users_create'))
        pwd_hash = generate_password_hash(password)
        conn = get_conn()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO users (username, password_hash, role) VALUES (%s,%s,%s)", (username, pwd_hash, role))
            conn.commit()
            flash('User created', 'success')
            return redirect(url_for('users_list'))
        except Exception as e:
            conn.rollback()
            flash('Error creating user: ' + str(e), 'danger')
        finally:
            cur.close()
            conn.close()
    return render_template('users/form.html')

# ---------- Helpers ----------
@app.template_filter('currency')
def currency(value):
    try:
        return f"${float(value):,.2f}"
    except Exception:
        return value

# ---------- App entry ----------
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)
