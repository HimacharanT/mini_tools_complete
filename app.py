from flask import Flask, render_template, request, redirect, url_for, send_file, flash
import os, io
from werkzeug.utils import secure_filename

from simfs.simulator import MiniFATFileSystem
from simlang.interpreter import run_program, InterpreterError

app = Flask(__name__)
app.secret_key = 'dev-secret-mini-fs'
UPLOAD_FOLDER = os.path.join(os.getcwd(), 'disks')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def disk_path(name):
    return os.path.join(UPLOAD_FOLDER, name)

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/fs')
def fs_index():
    disks = [f for f in os.listdir(UPLOAD_FOLDER) if os.path.isfile(os.path.join(UPLOAD_FOLDER, f))]
    return render_template('index.html', disks=disks)

@app.route('/create', methods=['POST'])
def create():
    name = request.form.get('disk_name') or 'disk.img'
    blocks = int(request.form.get('blocks') or 256)
    blocksize = int(request.form.get('blocksize') or 4096)
    maxfiles = int(request.form.get('maxfiles') or 128)
    path = disk_path(name)
    fs = MiniFATFileSystem(path)
    try:
        info = fs.create_disk(total_blocks=blocks, block_size=blocksize, max_files=maxfiles)
        flash(f'Created disk {name} ({info["total_blocks"]} blocks x {info["block_size"]} bytes)')
    except Exception as e:
        flash(str(e))
    return redirect(url_for('fs_index'))

@app.route('/disk/<disk>')
def view_disk(disk):
    path = disk_path(disk)
    if not os.path.exists(path):
        flash('Disk not found')
        return redirect(url_for('fs_index'))
    fs = MiniFATFileSystem(path)
    try:
        fs.open()
    except Exception as e:
        flash(f'Cannot open disk: {e}')
        return redirect(url_for('fs_index'))
    files = fs.list_files()
    fat = fs.read_fat()
    entries = fs.read_dir()
    return render_template('disk.html', disk=disk, files=files, fat=fat, entries=entries)

@app.route('/disk/<disk>/write', methods=['POST'])
def write_file(disk):
    path = disk_path(disk)
    if not os.path.exists(path):
        flash('Disk not found')
        return redirect(url_for('fs_index'))
    fs = MiniFATFileSystem(path)
    fs.open()
    filename = request.form.get('filename') or 'unnamed.bin'
    text_content = request.form.get('text_content')
    upload = request.files.get('upload')
    data = b''
    if upload and upload.filename:
        data = upload.read()
    else:
        data = (text_content or '').encode('utf-8')
    try:
        fs.write_file(filename, data)
        flash(f'Wrote {len(data)} bytes to {filename}')
    except Exception as e:
        flash(str(e))
    return redirect(url_for('view_disk', disk=disk))

@app.route('/disk/<disk>/read/<filename>')
def read_file(disk, filename):
    path = disk_path(disk)
    fs = MiniFATFileSystem(path)
    fs.open()
    try:
        data = fs.read_file(filename)
        return send_file(io.BytesIO(data), download_name=filename, as_attachment=True)
    except Exception as e:
        flash(str(e))
        return redirect(url_for('view_disk', disk=disk))

@app.route('/disk/<disk>/delete/<filename>', methods=['POST'])
def delete_file(disk, filename):
    path = disk_path(disk)
    fs = MiniFATFileSystem(path)
    fs.open()
    try:
        fs.delete_file(filename)
        flash(f'Deleted {filename}')
    except Exception as e:
        flash(str(e))
    return redirect(url_for('view_disk', disk=disk))

@app.route('/disk/<disk>/edit/<filename>', methods=['GET', 'POST'])
def edit_file(disk, filename):
    path = disk_path(disk)
    if not os.path.exists(path):
        flash('Disk not found')
        return redirect(url_for('fs_index'))

    fs = MiniFATFileSystem(path)
    fs.open()

    if request.method == 'POST':
        new_text = request.form.get('new_content', '')
        try:
            fs.write_file(filename, new_text.encode('utf-8'))
            flash(f'Saved {len(new_text)} bytes to {filename}')
        except Exception as e:
            flash(str(e))
        return redirect(url_for('view_disk', disk=disk))

    try:
        data = fs.read_file(filename)
    except Exception as e:
        flash(str(e))
        return redirect(url_for('view_disk', disk=disk))

    try:
        text = data.decode('utf-8')
        binary = False
    except Exception:
        text = data.decode('utf-8', errors='replace')
        binary = True

    word_count = len([w for w in text.split() if w.strip()])
    return render_template('edit.html', disk=disk, filename=filename, content=text, binary=binary, word_count=word_count)

@app.route('/disk/<disk>/delete', methods=['POST'])
def delete_disk(disk):
    path = disk_path(disk)
    if not os.path.exists(path):
        flash('Disk not found')
        return redirect(url_for('fs_index'))
    try:
        os.remove(path)
        flash(f'Deleted disk {disk}')
    except Exception as e:
        flash(f'Could not delete disk: {e}')
    return redirect(url_for('fs_index'))

@app.route('/disk/<disk>/download')
def download_disk(disk):
    path = disk_path(disk)
    if not os.path.exists(path):
        flash('Disk not found')
        return redirect(url_for('fs_index'))
    return send_file(path, as_attachment=True, download_name=disk)

@app.route('/disk/upload', methods=['POST'])
def upload_disk():
    upload = request.files.get('diskfile')
    if not upload or upload.filename == '':
        flash('No file selected for upload')
        return redirect(url_for('fs_index'))
    filename = secure_filename(upload.filename)
    if not filename.lower().endswith('.img'):
        flash('Only .img files are allowed')
        return redirect(url_for('fs_index'))
    dest = disk_path(filename)
    overwrite = request.form.get('overwrite') == 'on'
    if os.path.exists(dest) and not overwrite:
        flash('Disk already exists. Check "Overwrite" to replace it.')
        return redirect(url_for('fs_index'))
    try:
        upload.save(dest)
        flash(f'Uploaded disk {filename}')
    except Exception as e:
        flash(f'Upload failed: {e}')
    return redirect(url_for('fs_index'))

@app.route('/asm', methods=['GET'])
def asm_index():
    sample = """# Sample program
LET counter = 1
LET sum = 0
loop:
IF counter > 5 GOTO end
LET sum = sum + counter
LET counter = counter + 1
GOTO loop
end:
PRINT "Sum is:"
PRINT sum
END
"""
    return render_template('assembler.html', sample=sample, output_text='', vars_snapshot='')

@app.route('/asm/run', methods=['POST'])
def run_asm():
    program = request.form.get('program', '')
    try:
        output_lines, final_vars = run_program(program)
        output_text = '\n'.join(output_lines)
        vars_snapshot = '\n'.join(f"{k} = {v}" for k, v in sorted(final_vars.items()))
    except InterpreterError as e:
        output_text = f"Error: {e}"
        vars_snapshot = ''
    except Exception as e:
        output_text = f"Unhandled error: {e}"
        vars_snapshot = ''
    return render_template('assembler.html', sample=program, output_text=output_text, vars_snapshot=vars_snapshot)

@app.context_processor
def inject_home():
    return dict(home_url=url_for('home'))

if __name__ == '__main__':
    app.run(debug=True)
