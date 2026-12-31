import os
import uuid
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SECRET_KEY'] = 'rahasia-emarket-2026-v2'
app.config['DATABASE'] = os.path.join(app.root_path, 'emarket.db')
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


def get_db():
    if 'db' not in g:
        conn = sqlite3.connect(app.config['DATABASE'])
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(error):
    db_conn = g.pop('db', None)
    if db_conn is not None:
        db_conn.close()


def simpan_gambar(gambar_file, fallback=''):
    if not gambar_file or not gambar_file.filename:
        return fallback
    ext = os.path.splitext(secure_filename(gambar_file.filename))[1].lower()
    if ext not in {'.jpg', '.jpeg', '.png', '.webp', '.gif'}:
        ext = '.jpg'
    filename = f"{uuid.uuid4().hex[:12]}{ext}"
    gambar_file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    return filename


def init_db():
    conn = sqlite3.connect(app.config['DATABASE'])
    conn.execute('PRAGMA foreign_keys = ON')
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS admin (
            AdminID INTEGER PRIMARY KEY AUTOINCREMENT,
            Nama TEXT NOT NULL,
            Email TEXT UNIQUE NOT NULL,
            Password TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pembeli (
            PembeliID INTEGER PRIMARY KEY AUTOINCREMENT,
            Nama TEXT NOT NULL,
            Email TEXT UNIQUE NOT NULL,
            Password TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS produk (
            ProdukID INTEGER PRIMARY KEY AUTOINCREMENT,
            AdminID INTEGER NOT NULL,
            NamaProduk TEXT NOT NULL,
            Harga REAL NOT NULL,
            Deskripsi TEXT,
            Gambar TEXT,
            FOREIGN KEY (AdminID) REFERENCES admin (AdminID)
        );

        CREATE TABLE IF NOT EXISTS pesanan (
            PesananID INTEGER PRIMARY KEY AUTOINCREMENT,
            PembeliID INTEGER NOT NULL,
            ProdukID INTEGER NOT NULL,
            Jumlah INTEGER NOT NULL DEFAULT 1,
            TotalHarga REAL NOT NULL,
            TanggalPesan TEXT NOT NULL,
            FOREIGN KEY (PembeliID) REFERENCES pembeli (PembeliID),
            FOREIGN KEY (ProdukID) REFERENCES produk (ProdukID) ON DELETE CASCADE
        );
    """)

    admin_row = cur.execute('SELECT AdminID FROM admin LIMIT 1').fetchone()
    if not admin_row:
        cur.execute(
            'INSERT INTO admin (Nama, Email, Password) VALUES (?, ?, ?)',
            ('Admin Utama', 'admin@emarket.com', generate_password_hash('admin123'))
        )
        conn.commit()
        admin_id = cur.lastrowid
    else:
        admin_id = admin_row[0]

    if not cur.execute('SELECT ProdukID FROM produk LIMIT 1').fetchone():
        contoh_produk = [
            (admin_id, 'Produk A', 100000, 'Deskripsi singkat untuk Produk A berkualitas tinggi.', ''),
            (admin_id, 'Produk B', 150000, 'Deskripsi singkat untuk Produk B pilihan terbaik.', ''),
            (admin_id, 'Produk C', 200000, 'Deskripsi singkat untuk Produk C edisi terbaru.', ''),
        ]
        cur.executemany(
            'INSERT INTO produk (AdminID, NamaProduk, Harga, Deskripsi, Gambar) VALUES (?, ?, ?, ?, ?)',
            contoh_produk
        )

    conn.commit()
    conn.close()


# ==========================================
# ROUTE PEMBELI
# ==========================================
@app.route('/')
def beranda():
    db_conn = get_db()
    q = request.args.get('q', '').strip()
    if q:
        rows = db_conn.execute(
            'SELECT * FROM produk WHERE NamaProduk LIKE ? ORDER BY ProdukID DESC',
            (f'%{q}%',)
        ).fetchall()
    else:
        rows = db_conn.execute('SELECT * FROM produk ORDER BY ProdukID DESC').fetchall()
    return render_template('beranda.html', produk_list=rows, query=q)


@app.route('/login', methods=['GET', 'POST'])
def login_pembeli():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']
        pembeli = get_db().execute('SELECT * FROM pembeli WHERE Email = ?', (email,)).fetchone()
        if pembeli and check_password_hash(pembeli['Password'], password):
            session['pembeli_id'] = pembeli['PembeliID']
            session['pembeli_nama'] = pembeli['Nama']
            next_url = session.pop('next_url', None)
            flash('Berhasil login sebagai Pembeli.', 'success')
            return redirect(next_url or url_for('beranda'))
        flash('Email atau password salah.', 'danger')
    return render_template('login_pembeli.html')


@app.route('/register', methods=['GET', 'POST'])
def register_pembeli():
    if request.method == 'POST':
        nama = request.form['nama'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        db_conn = get_db()
        if db_conn.execute('SELECT PembeliID FROM pembeli WHERE Email = ?', (email,)).fetchone():
            flash('Email sudah terdaftar. Gunakan email lain atau silakan login.', 'danger')
            return redirect(url_for('register_pembeli'))
        db_conn.execute(
            'INSERT INTO pembeli (Nama, Email, Password) VALUES (?, ?, ?)',
            (nama, email, generate_password_hash(password))
        )
        db_conn.commit()
        flash('Akun berhasil dibuat. Silakan login menggunakan akun tersebut.', 'success')
        return redirect(url_for('login_pembeli'))
    return render_template('register_pembeli.html')


@app.route('/logout')
def logout():
    session.pop('pembeli_id', None)
    session.pop('pembeli_nama', None)
    session.pop('pesanan_selesai', None)
    session.pop('next_url', None)
    flash('Anda telah logout.', 'info')
    return redirect(url_for('beranda'))


@app.route('/produk/<int:produk_id>', methods=['GET', 'POST'])
def lihat_produk(produk_id):
    db_conn = get_db()
    produk = db_conn.execute('SELECT * FROM produk WHERE ProdukID = ?', (produk_id,)).fetchone()
    if not produk:
        return 'Produk tidak ditemukan', 404

    if request.method == 'POST':
        if 'pembeli_id' not in session:
            session['next_url'] = url_for('lihat_produk', produk_id=produk_id)
            flash('Silakan login atau buat akun terlebih dahulu untuk memesan produk.', 'warning')
            return redirect(url_for('login_pembeli'))
        jumlah = max(1, int(request.form.get('jumlah', 1)))
        total_harga = produk['Harga'] * jumlah
        db_conn.execute(
            '''INSERT INTO pesanan (PembeliID, ProdukID, Jumlah, TotalHarga, TanggalPesan)
               VALUES (?, ?, ?, ?, ?)''',
            (session['pembeli_id'], produk['ProdukID'], jumlah, total_harga, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        )
        db_conn.commit()
        session['pesanan_selesai'] = False
        flash('Produk berhasil ditambahkan ke pesanan.', 'success')
        return redirect(url_for('halaman_pesanan'))
    return render_template('lihat_produk.html', produk=produk)


@app.route('/pesanan')
def halaman_pesanan():
    if 'pembeli_id' not in session:
        session['next_url'] = url_for('halaman_pesanan')
        flash('Silakan login atau buat akun terlebih dahulu.', 'warning')
        return redirect(url_for('login_pembeli'))
    rows = get_db().execute(
        '''SELECT ps.*, pr.NamaProduk, pr.Harga, pr.Gambar
           FROM pesanan ps
           JOIN produk pr ON ps.ProdukID = pr.ProdukID
           WHERE ps.PembeliID = ?
           ORDER BY ps.PesananID DESC''',
        (session['pembeli_id'],)
    ).fetchall()
    pesanan_list = [
        {
            **dict(r),
            'produk': {'NamaProduk': r['NamaProduk'], 'Harga': r['Harga'], 'Gambar': r['Gambar']}
        }
        for r in rows
    ]
    grand_total = sum(item['TotalHarga'] for item in pesanan_list)
    return render_template('pesanan.html', pesanan_list=pesanan_list, grand_total=grand_total)


@app.route('/pesanan/ubah/<int:pesanan_id>', methods=['POST'])
def ubah_jumlah_pesanan(pesanan_id):
    if 'pembeli_id' not in session:
        return redirect(url_for('login_pembeli'))
    db_conn = get_db()
    row = db_conn.execute(
        '''SELECT ps.Jumlah, pr.Harga
           FROM pesanan ps
           JOIN produk pr ON ps.ProdukID = pr.ProdukID
           WHERE ps.PesananID = ? AND ps.PembeliID = ?''',
        (pesanan_id, session['pembeli_id'])
    ).fetchone()
    if row:
        jumlah = row['Jumlah']
        aksi = request.form.get('aksi')
        if aksi == 'tambah':
            jumlah += 1
        elif aksi == 'kurang' and jumlah > 1:
            jumlah -= 1
        db_conn.execute(
            'UPDATE pesanan SET Jumlah = ?, TotalHarga = ? WHERE PesananID = ?',
            (jumlah, jumlah * row['Harga'], pesanan_id)
        )
        db_conn.commit()
    return redirect(url_for('halaman_pesanan'))


@app.route('/pesanan/hapus/<int:pesanan_id>', methods=['POST'])
def hapus_pesanan(pesanan_id):
    if 'pembeli_id' not in session:
        return redirect(url_for('login_pembeli'))
    db_conn = get_db()
    db_conn.execute(
        'DELETE FROM pesanan WHERE PesananID = ? AND PembeliID = ?',
        (pesanan_id, session['pembeli_id'])
    )
    db_conn.commit()
    flash('Pesanan dihapus.', 'info')
    return redirect(url_for('halaman_pesanan'))


@app.route('/pesanan/checkout', methods=['POST'])
def checkout_pesanan():
    if 'pembeli_id' not in session:
        return redirect(url_for('login_pembeli'))

    session['pesanan_selesai'] = True

    flash('Checkout berhasil diproses!', 'success')
    return redirect(url_for('halaman_pesanan'))


# ==========================================
# ROUTE ADMIN
# ==========================================
@app.route('/admin/login', methods=['GET', 'POST'])
def login_admin():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']
        admin = get_db().execute('SELECT * FROM admin WHERE Email = ?', (email,)).fetchone()
        if admin and check_password_hash(admin['Password'], password):
            session['admin_id'] = admin['AdminID']
            session['admin_nama'] = admin['Nama']
            flash('Berhasil login sebagai Admin.', 'success')
            return redirect(url_for('admin_produk'))
        flash('Email atau password admin salah.', 'danger')
    return render_template('login_admin.html')


@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_id', None)
    session.pop('admin_nama', None)
    flash('Anda telah logout dari Admin.', 'info')
    return redirect(url_for('login_admin'))


@app.route('/admin/produk')
def admin_produk():
    if 'admin_id' not in session:
        return redirect(url_for('login_admin'))
    produk_list = get_db().execute('SELECT * FROM produk ORDER BY ProdukID DESC').fetchall()
    return render_template('admin_produk.html', produk_list=produk_list)


@app.route('/admin/produk/tambah', methods=['GET', 'POST'])
def admin_tambah_produk():
    if 'admin_id' not in session:
        return redirect(url_for('login_admin'))
    if request.method == 'POST':
        nama = request.form['nama_produk']
        harga = float(request.form['harga'])
        deskripsi = request.form['deskripsi']
        filename = simpan_gambar(request.files.get('gambar'), fallback='')

        db_conn = get_db()
        db_conn.execute(
            'INSERT INTO produk (AdminID, NamaProduk, Harga, Deskripsi, Gambar) VALUES (?, ?, ?, ?, ?)',
            (session['admin_id'], nama, harga, deskripsi, filename)
        )
        db_conn.commit()
        flash('Produk berhasil ditambahkan.', 'success')
        return redirect(url_for('admin_produk'))
    return render_template('admin_form_produk.html', mode='Tambah', produk=None)


@app.route('/admin/produk/ubah/<int:produk_id>', methods=['GET', 'POST'])
def admin_ubah_produk(produk_id):
    if 'admin_id' not in session:
        return redirect(url_for('login_admin'))
    db_conn = get_db()
    produk = db_conn.execute('SELECT * FROM produk WHERE ProdukID = ?', (produk_id,)).fetchone()
    if not produk:
        return 'Produk tidak ditemukan', 404

    if request.method == 'POST':
        nama = request.form['nama_produk']
        harga = float(request.form['harga'])
        deskripsi = request.form['deskripsi']
        filename = simpan_gambar(request.files.get('gambar'), fallback=produk['Gambar'] or '')

        db_conn.execute(
            'UPDATE produk SET NamaProduk = ?, Harga = ?, Deskripsi = ?, Gambar = ? WHERE ProdukID = ?',
            (nama, harga, deskripsi, filename, produk_id)
        )
        db_conn.commit()
        flash('Produk berhasil diubah.', 'success')
        return redirect(url_for('admin_produk'))
    return render_template('admin_form_produk.html', mode='Ubah', produk=produk)


@app.route('/admin/produk/hapus/<int:produk_id>', methods=['POST'])
def admin_hapus_produk(produk_id):
    if 'admin_id' not in session:
        return redirect(url_for('login_admin'))
    db_conn = get_db()
    db_conn.execute('DELETE FROM produk WHERE ProdukID = ?', (produk_id,))
    db_conn.commit()
    flash('Produk berhasil dihapus.', 'info')
    return redirect(url_for('admin_produk'))


@app.route('/admin/pesanan')
def admin_pesanan():
    if 'admin_id' not in session:
        return redirect(url_for('login_admin'))
    rows = get_db().execute(
        '''SELECT ps.*, pb.Nama AS NamaPembeli, pr.NamaProduk
           FROM pesanan ps
           JOIN pembeli pb ON ps.PembeliID = pb.PembeliID
           JOIN produk pr ON ps.ProdukID = pr.ProdukID
           ORDER BY ps.PesananID DESC'''
    ).fetchall()
    pesanan_list = [
        {
            **dict(r),
            'pembeli': {'Nama': r['NamaPembeli']},
            'produk': {'NamaProduk': r['NamaProduk']}
        }
        for r in rows
    ]
    return render_template('admin_pesanan.html', pesanan_list=pesanan_list)


if __name__ == '__main__':
    init_db()
    app.run(host='127.0.0.1', port=5000, debug=False)
