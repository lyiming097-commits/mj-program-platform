"""Static App isolation guard. No credentials, requests or database connections."""
import ast,json,re
from pathlib import Path
app=Path(__file__).resolve().parents[1]
issues=[];files=0
for folder,extensions in [('backend/production_scheduling_api',{'.py'}),('frontend/src',{'.js','.vue','.css'})]:
    for path in (app/folder).rglob('*'):
        if not path.is_file() or path.suffix not in extensions:continue
        files+=1;text=path.read_text()
        # The backend's versioned internal HTTP adapter is now an intentional
        # integration. Public procurement APIs, source and database ownership
        # remain outside this App, including in browser code.
        references=text.replace('/api/internal/procurement-management/production/v1','') if folder.startswith('backend/') else text
        if re.search(r'/api/procurement-management|/procurement-management/|apps/procurement-management|procurement_management_api',references):
            issues.append(str(path.relative_to(app)))
        if path.suffix=='.py':
            for node in ast.walk(ast.parse(text)):
                if isinstance(node,ast.ImportFrom) and (node.module or '').startswith(('procurement_management_api','crm_api')):
                    issues.append(str(path.relative_to(app)))
                if isinstance(node,ast.Import) and any(alias.name.startswith(('procurement_management_api','crm_api')) for alias in node.names):
                    issues.append(str(path.relative_to(app)))
manifest=json.loads((app/'app.manifest.yaml').read_text())
assert manifest['id']=='production-scheduling'
services=manifest['compose']['services']
assert set(services)=={'production-scheduling-backend','production-scheduling-frontend','production-scheduling-postgres','production-scheduling-production-worker','production-scheduling-material-worker'}
assert services['production-scheduling-backend']['environment']['DB_NAME']=='production_scheduling_db'
worker=services['production-scheduling-production-worker']
assert worker['environment']['DB_NAME']=='production_scheduling_db'
assert worker['image']==services['production-scheduling-backend']['image']
assert worker['command']==['python','manage.py','sync_production_bridge','--watch']
material_worker=services['production-scheduling-material-worker']
assert material_worker['environment']['DB_NAME']=='production_scheduling_db'
assert material_worker['image']==services['production-scheduling-backend']['image']
assert material_worker['command']==['python','manage.py','sync_process_materials','--watch']
assert material_worker['networks']==worker['networks']
assert 'production_scheduling_media:/app/media' in services['production-scheduling-backend']['volumes']
assert not issues,issues
print(json.dumps({'filesChecked':files,'crossAppBusinessReferences':issues,'independentServices':sorted(services),'separateMediaVolume':True},ensure_ascii=False,indent=2))
