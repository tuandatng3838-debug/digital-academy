"""Document public response/security metadata for the generated FastAPI contract."""
S={'type':'string'};N={'type':['string','null']};B={'type':'boolean'};I={'type':'integer'}
def obj(**props):return {'type':'object','properties':props,'additionalProperties':True}
def arr(item):return {'type':'array','items':item}
ID=obj(id=S)
USER=obj(id=S,username=S,display_name=S,role=S)
SESSION=obj(user=USER,csrf_token=S)
GROUP=obj(id=S,name=S,owner_id=S)
PERSON=obj(id=S,display_name=S)
CONV=obj(id=S,title=S,member_ids=arr(S),created_at=S)
MSG=obj(id=S,text=S,sender_id=S,sender_name=S,created_at=S)
TASK=obj(id=S,title=S,description=S,status=S,due_at=N,assignee_id=S)
CAL=obj(id=S,title=S,description=S,start_at=S,end_at=N,group_id=N,kind=S)
REM=obj(id=S,title=S,remind_at=S,source_type=N,source_id=N,due=B)
ANN=obj(id=S,title=S,body=S,created_at=S,acknowledged_at=N,group_id=S)
NOTICE=obj(id=S,kind=S,source_type=S,source_id=S,created_at=S,read_at=N)
FILE=obj(id=S,parent_type=S,parent_id=S,name=S,size_bytes=I,media_type=S,created_at=S)
ASSIGN=obj(id=S,course_id=S,author_id=S,title=S,description=S,due_at=N)
MATERIAL=obj(id=S,course_id=S,author_id=S,title=S,body=S)
SUB=obj(id=S,assignment_id=S,author_id=S,body=S,feedback=N,grade=N)
DRAFT=obj(id=S,title=S,description=S,due_at=N,status=S,version=I,provider=S,action=S,missing_fields=arr(S),source_type=N,source_id=N)
ERROR=obj(detail=S)
MAPPING={
 '/api/runtime':obj(profile=S,deployment_id=S,ai_mode=S),'/api/health':obj(status=S,modules=I,expected=I),'/api/ready':obj(status=S),
 '/api/auth/login':SESSION,'/api/auth/me':SESSION,'/api/auth/logout':obj(ok=B),'/api/auth/activate':obj(activated=B),
 '/api/directory/users':arr(PERSON),'/api/directory/groups':arr(GROUP),'/api/directory/admin/users':arr(obj(id=S,username=S,display_name=S,role=S,active=B)),
 '/api/directory/users/{user_id}':obj(id=S,username=S,display_name=S,role=S,active=B),'/api/directory/users/{user_id}/enrollment':obj(code=S,expires_at=S),
 '/api/directory/users/import/preview':obj(id=S,rows=arr(obj(username=S,display_name=S,role=S,group_ids=arr(S))),issues=arr(obj(row=I,code=S)),can_confirm=B),
 '/api/directory/users/import/confirm':obj(id=S,created_count=I),
 '/api/dashboard':obj(tasks=I,open_tasks=I,events=I,announcements=I,unread_notifications=I,deadlines=arr(CAL),upcoming_reminders=arr(REM)),
 '/api/tasks/{id}':TASK,'/api/announcements/{id}/ack':obj(id=S,acknowledged_at=N),'/api/notifications/{id}/read':NOTICE,
 '/api/courses':arr(GROUP),'/api/submissions/{submission_id}/feedback':SUB,
 '/api/push/config':obj(enabled=B,public_key=N),'/api/push/subscriptions':obj(id=S),
 '/api/push/live/config':obj(enabled=B,public_key=N),'/api/push/live/subscriptions':obj(id=S),
 '/api/copilot/draft':DRAFT,'/api/copilot/drafts':arr(DRAFT),'/api/copilot/drafts/{draft_id}':DRAFT,'/api/copilot/drafts/{draft_id}/cancel':DRAFT,'/api/copilot/drafts/{draft_id}/confirm':obj(id=S,status=S,task_id=S),
}
COLLECTIONS={'/api/conversations':CONV,'/api/conversations/{id}/messages':MSG,'/api/tasks':TASK,'/api/calendar':CAL,'/api/reminders':REM,'/api/announcements':ANN,'/api/notifications':NOTICE,'/api/files':FILE,'/api/courses/{course_id}/assignments':ASSIGN,'/api/courses/{course_id}/materials':MATERIAL,'/api/assignments/{assignment_id}/submissions':SUB}
def enrich(schema,office_paths,public):
    sec=schema.setdefault('components',{}).setdefault('securitySchemes',{})
    for profile in ('office','lms'):sec[profile+'Session']={'type':'apiKey','in':'cookie','name':'academy_'+profile+'_session'}
    schema['info']['description']='Union contract for separately deployed profiles. Response DTO/security metadata derived from the current implementation.'
    for path,methods in schema['paths'].items():
        for method,operation in methods.items():
            if 'operationId' not in operation:continue
            profiles=['office','lms'] if method in office_paths.get(path,{}) else ['lms']
            operation['x-profiles']=profiles
            if path not in public:operation['security']=[{p+'Session':[]} for p in profiles]
            else:operation['security']=[]
            if method in {'post','patch','put','delete'}:
                params=operation.setdefault('parameters',[])
                params.append({'name':'Origin','in':'header','required':True,'schema':S,'description':'Exact deployment origin'})
                if path not in public:params.append({'name':'X-CSRF-Token','in':'header','required':True,'schema':S})
            if path in COLLECTIONS:success=arr(COLLECTIONS[path]) if method=='get' else COLLECTIONS[path]
            else:success=MAPPING.get(path,obj())
            for code,response in operation['responses'].items():
                if not code.startswith('2'):
                    if code=='422':response['content']={'application/json':{'schema':ERROR}}
                    continue
                if code=='204':response.pop('content',None);continue
                if path=='/api/files/{id}':response['content']={'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}
                else:response['content']={'application/json':{'schema':success}}
            if path=='/api/files' and method=='post':operation['requestBody']={'required':True,'content':{'multipart/form-data':{'schema':{'type':'object','required':['file','parent_type','parent_id'],'properties':{'file':{'type':'string','format':'binary'},'parent_type':{'type':'string','enum':['conversation','course']},'parent_id':S}}}}}
            if path=='/api/directory/users/import/preview':operation['requestBody']={'required':True,'content':{'multipart/form-data':{'schema':{'type':'object','required':['file'],'properties':{'file':{'type':'string','format':'binary'}}}}}}
