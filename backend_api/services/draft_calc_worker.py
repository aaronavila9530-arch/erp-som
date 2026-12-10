"""Private UNO worker. Only the parent process can submit local file paths."""
import json
import sys
import time
import uno


def prop(name,value):
    p=uno.createUnoStruct('com.sun.star.beans.PropertyValue');p.Name=name;p.Value=value
    return p


def main():
    local=uno.getComponentContext()
    resolver=local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver',local)
    for attempt in range(200):
        try:
            ctx=resolver.resolve('uno:pipe,name='+sys.argv[1]+';urp;StarOffice.ComponentContext');break
        except Exception:
            if attempt==199:raise
            time.sleep(.1)
    desktop=ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop',ctx)
    print(json.dumps({'ready':True}),flush=True)
    for line in sys.stdin:
        doc=None
        try:
            job=json.loads(line)
            doc=desktop.loadComponentFromURL(uno.systemPathToFileUrl(job['source']),'_blank',0,(
                prop('Hidden',True),prop('ReadOnly',False),
                prop('MacroExecutionMode',uno.getConstantByName('com.sun.star.document.MacroExecMode.NEVER_EXECUTE')),
                prop('UpdateDocMode',uno.getConstantByName('com.sun.star.document.UpdateDocMode.NO_UPDATE'))))
            if doc is None:raise RuntimeError('No se pudo abrir el libro de calculo.')
            doc.calculateAll()
            doc.storeAsURL(uno.systemPathToFileUrl(job['target']),(
                prop('FilterName','Calc MS Excel 2007 XML'),prop('Overwrite',True)))
            response={'ok':True}
        except Exception as exc:response={'error':str(exc)}
        finally:
            if doc is not None:doc.close(True)
        print(json.dumps(response),flush=True)


if __name__=='__main__':main()
