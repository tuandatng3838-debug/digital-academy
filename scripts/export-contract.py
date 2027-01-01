"""Export the current API contract without starting services or using credentials."""
import json,sys,tempfile
from pathlib import Path
from fastapi.routing import APIRoute, APIWebSocketRoute
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'apps/api'))
from app.core import Config,get_principal
from app.main import create_app,MODULES
from app.auth import router as auth_router
from importlib import import_module

def depends_on(node,call):
    return node.call is call or any(depends_on(d,call) for d in node.dependencies)

with tempfile.TemporaryDirectory() as d:
    base=Path(d)
    app=create_app(Config('lms','contract-example','sqlite:///'+str(base/'unused.db'),base/'unused-files','http://localhost','disabled',True,False,'http://127.0.0.1:18749/v1/chat/completions'))
    office=create_app(Config('office','contract-office','sqlite:///'+str(base/'unused-office.db'),base/'unused-office-files','http://localhost','disabled',True,False,'http://127.0.0.1:18749/v1/chat/completions'))
    office_paths=office.openapi()['paths']
    assert not any(p.startswith(('/api/courses','/api/assignments','/api/submissions')) for p in office_paths)
    public={'/api/runtime','/api/health','/api/ready','/api/auth/login','/api/auth/activate'}
    inventory=[];seen=set()
    routes=list(app.routes)+list(auth_router.routes)
    for module in MODULES: routes.extend(import_module("app.modules."+module).router.routes)
    for route in routes:
        if not getattr(route,"path", "").startswith('/api/'):continue
        if isinstance(route,APIWebSocketRoute):
            inventory.append({'path':route.path,'methods':['WEBSOCKET'],'authorization':'origin + cookie session + membership; live revocation checks'});continue
        if not isinstance(route,APIRoute):continue
        methods=sorted(route.methods);protected=depends_on(route.dependant,get_principal)
        if route.path not in public and not protected:raise RuntimeError('Missing authorization: '+route.path)
        for method in methods:
            key=(route.path,method)
            if key in seen:raise RuntimeError('Duplicate route')
            seen.add(key)
        inventory.append({'path':route.path,'methods':methods,'authorization':'session and CSRF on writes' if protected else 'public minimal or origin-checked enrollment/login'})
    schema=app.openapi();operations=[]
    for path,item in schema['paths'].items():
        if not path.startswith('/api/'):continue
        for method,operation in item.items():
            if isinstance(operation,dict) and 'operationId' in operation:operations.append(operation['operationId'])
    assert len(operations)==len(set(operations))==len(seen)
    schema['paths']={path:item for path,item in schema['paths'].items() if path.startswith('/api/')}
    # Enrich the generated route/request contract with public DTO shapes and documented security.
    from contract_responses import enrich
    enrich(schema,office_paths,public)
    (root/'docs/api/openapi.json').write_text(json.dumps(schema,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
    (root/'docs/api/ROUTES.json').write_text(json.dumps(sorted(inventory,key=lambda x:(x['path'],x['methods'])),indent=2)+'\n')
    print(f'{len(seen)} unique HTTP operations, {sum(isinstance(r,APIWebSocketRoute) for r in routes)} websocket route, protected API dependency checks PASS')
