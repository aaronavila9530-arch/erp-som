"""Reuse one isolated LibreOffice process; serialize jobs, close every document."""
import atexit
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import uuid

log=logging.getLogger(__name__)
_lock=threading.Lock()
_reader=ThreadPoolExecutor(max_workers=1,thread_name_prefix='draft-calc-reader')
_worker=_office=_folder=None


def stop():
    global _worker,_office,_folder
    for process in (_worker,_office):
        if process is not None:
            try:process.terminate();process.wait(timeout=5)
            except Exception:
                try:process.kill();process.wait(timeout=5)
                except Exception:pass
            for stream in (process.stdin,process.stdout,process.stderr):
                if stream is not None:
                    try:stream.close()
                    except OSError:pass
    _worker=_office=None
    if _folder is not None:
        try:_folder.cleanup()
        except OSError:pass
        _folder=None


atexit.register(stop)


def response():
    line=_reader.submit(_worker.stdout.readline).result(timeout=120)
    if not line:raise RuntimeError('El motor de calculo se cerro.')
    result=json.loads(line)
    if result.get('error'):raise RuntimeError(result['error'])
    return result


def convert(binary,source=None,target=None):
    global _worker,_office,_folder
    python=Path(binary).parent/'python.exe' if os.name=='nt' else Path('/usr/bin/python3')
    if not python.exists():return False
    with _lock:
        try:
            if _worker is None or _worker.poll() is not None or _office.poll() is not None:
                stop()
                from services.draft_web_workbook import office_profile
                _folder=tempfile.TemporaryDirectory(prefix='draft_engine_')
                profile=office_profile(Path(_folder.name)/'profile','es-CR')
                pipe='som_draft_'+uuid.uuid4().hex
                flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
                _office=subprocess.Popen([binary,'-env:UserInstallation='+profile,'--headless','--nologo',
                    '--nodefault','--norestore','--accept=pipe,name='+pipe+';urp;StarOffice.ServiceManager'],
                    stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=flags)
                _worker=subprocess.Popen([str(python),'-u',str(Path(__file__).with_name('draft_calc_worker.py')),pipe],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',creationflags=flags)
                if not response().get('ready'):raise RuntimeError('El motor no esta listo.')
            if source is None:return True
            _worker.stdin.write(json.dumps({'source':str(source),'target':str(target)})+'\n');_worker.stdin.flush()
            if not response().get('ok'):raise RuntimeError('Calculo incompleto.')
            return True
        except Exception:
            log.exception('Draft warm calculation failed; using isolated conversion')
            stop()
            return False


def prewarm():
    import shutil
    binary=os.environ.get('LIBREOFFICE_PATH') or shutil.which('soffice') or shutil.which('libreoffice')
    if binary:threading.Thread(target=convert,args=(binary,),name='draft-engine-start',daemon=True).start()
