"""Bounded persistent boot/fault evidence. Never controls hardware or retries."""
import io
import json
import os
import sys

PATH='control-trace.json'


def _append(event,path):
    try:
        events=[]
        try:
            with open(path) as source:events=json.loads(source.read(24000))
            if not isinstance(events,list):events=[]
        except (OSError,ValueError):pass
        events=(events+[event])[-8:]
        temp=path+'.tmp'
        with open(temp,'w') as target:json.dump(events,target)
        os.rename(temp,path)
        return True
    except Exception:
        # Diagnostic storage must never replace the original fault or prevent
        # the runtime's existing safe-output cleanup and watchdog behavior.
        return False


def record_boot(reset_cause,session,path=PATH):
    return _append(dict(kind='boot',reset_cause=reset_cause,session=session),path)


def record_fault(error,session,path=PATH):
    try:
        output=io.StringIO()
        if hasattr(sys,'print_exception'):sys.print_exception(error,output)
        else:
            import traceback
            traceback.print_exception(type(error),error,error.__traceback__,file=output)
        trace=output.getvalue()[-2000:]
        return _append(dict(kind='exception',session=session,trace=trace),path)
    except Exception:return False
