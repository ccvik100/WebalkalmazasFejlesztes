"""One master API secret, user-scoped records. No model downloads or GPU tests."""
from offlineai import main as web


def h(base, owner):
    return {**base, 'X-Owner-Id': owner}


def test_profiles_require_owner_and_are_isolated(api):
    c, key = api
    a = h(key, 'single-key-alice')
    b = h(key, 'single-key-bob')
    assert c.get('/v1/persons', headers={'X-Api-Key':key['X-Api-Key']}).status_code == 400
    assert c.get('/v1/persons', headers={**a, 'X-Api-Key':'wrong'}).status_code == 401
    response = c.post('/v1/persons', headers=a, json={'name':'Kovács Anna'})
    assert response.status_code == 200, response.text
    assert any(p['id'] == response.json()['id'] for p in c.get('/v1/persons',headers=a).json())
    assert not any(p['id'] == response.json()['id'] for p in c.get('/v1/persons',headers=b).json())
    assert c.delete(f"/v1/persons/{response.json()['id']}",headers=b).status_code == 404
    assert c.delete(f"/v1/persons/{response.json()['id']}",headers=a).status_code == 200


def test_jobs_upload_ownership_cancel_and_delete(api, monkeypatch):
    c, key=api
    a=h(key,'single-key-alice')
    b=h(key,'single-key-bob')
    monkeypatch.setattr(web.executor,'submit',lambda *args:None)
    r=c.post('/v1/audio/jobs',headers=a,files={'audio':('teszt.mp3',b'abc','audio/mpeg')})
    assert r.status_code==202,r.text
    jid=r.json()['id']
    assert c.get(f'/v1/jobs/{jid}',headers=a).status_code==200
    assert c.get(f'/v1/jobs/{jid}',headers=b).status_code==404
    assert c.delete(f'/v1/jobs/{jid}',headers=a).status_code==409
    assert c.post(f'/v1/jobs/{jid}/cancel',headers=a).status_code==200
    assert c.delete(f'/v1/jobs/{jid}',headers=b).status_code==404
    assert c.delete(f'/v1/jobs/{jid}',headers=a).status_code==200
    assert c.get(f'/v1/jobs/{jid}',headers=a).status_code==404


def test_legacy_tenant_api_not_exposed(api):
    c,key=api
    assert c.post('/v1/tenants',headers=key,json={'tenant_id':'legacy_x','label':'old'}).status_code==404
    assert c.get('/v1/tenants/legacy_x/persons',headers=key).status_code==404
