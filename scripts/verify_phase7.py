import argparse, pathlib, re, sys, traceback
from playwright.sync_api import sync_playwright
sys.path.insert(0,'scripts')
from smoke_workflow import credentials

parser=argparse.ArgumentParser(description="Verify Phase 7 on a disposable local stack")
parser.add_argument('--env-file',type=pathlib.Path,required=True)
parser.add_argument('--output',type=pathlib.Path,required=True)
parser.add_argument('--live-port',type=int,default=8080)
parser.add_argument('--demo-port',type=int,default=8090)
parser.add_argument('--chromium')
parser.add_argument('--confirm-disposable',action='store_true')
args=parser.parse_args()
if not args.confirm_disposable or not all(1024<=n<=65535 for n in (args.live_port,args.demo_port)):
    parser.error('Explicitly confirm a disposable loopback-only stack')
out=args.output;out.mkdir(parents=True,exist_ok=True)
_,token,_=credentials(args.env_file)
def navigate(p,label):
    if p.viewport_size['width']<721:
        p.get_by_role('button',name='Toggle navigation').click()
    p.get_by_role('button',name=label,exact=True).click()
def check(p):
    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'document overflow'
def capture(p,name):
    check(p);p.evaluate('window.scrollTo(0,0)');p.screenshot(path=out/(name+'.png'),animations='disabled')
def start(p,scenario):
    previous=p.get_by_label('Recent runs').input_value() if p.get_by_label('Recent runs').count() else ''
    p.get_by_label('Scenario',exact=True).select_option(scenario)
    p.get_by_role('button',name='Start scenario',exact=True).click()
    p.get_by_role('button',name='View incident',exact=True).wait_for()
    p.wait_for_function("(previous)=>{const select=document.querySelector('[aria-label=\"Recent runs\"]');return select&&select.value&&select.value!==previous;}",arg=previous)
    p.wait_for_function("() => Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='View incident'&&!b.disabled)")
def selected_incident(p):
    text = p.locator('.run-state > span').inner_text()
    match = re.search(r'Incident #(\d+)', text)
    assert match and '7 synthetic events' in text, 'run receipt lacks correlated incident'
    return int(match.group(1))

def assert_open_incident(p, incident_id):
    # Playwright's visibility checks alone also pass for off-screen elements.
    # Check the exact incident, loaded details, focus AND actual viewport.
    panel = p.get_by_role('region', name='Incident detail')
    panel.get_by_role('heading', name=f'Incident #{incident_id}', exact=True).wait_for()
    panel.get_by_role('button', name='Open analysis').wait_for()
    p.wait_for_function("""(id) => {
        const panel = document.querySelector('[aria-label="Incident detail"]');
        const header = panel?.querySelector('h2');
        const box = header?.getBoundingClientRect();
        return header?.textContent === 'Incident #' + id &&
            document.activeElement === panel && box.top >= 0 && box.bottom <= innerHeight;
    }""", arg=incident_id)
    check(p)

def verify_citations(p):
    # Exercise native keyboard activation as well as pointer interaction.
    hypothesis = p.locator('.hypotheses').first.get_by_role('button', name=re.compile(r'^Event #')).first
    recommendation = p.locator('.hypotheses').last.get_by_role('button', name=re.compile(r'^Event #')).first
    hypothesis.wait_for()

    def inspect(button, activation):
        ident = int(re.search(r'Event #(\d+)', button.inner_text()).group(1))
        original = p.locator('.timeline > li').filter(has_text=re.compile(rf'Event #{ident} ·'))
        original.wait_for()
        payload = original.locator('pre').text_content()
        if activation == 'click':
            button.click()
        else:
            button.press(activation)
        region = p.get_by_role('region', name=f'Cited evidence event #{ident}', exact=True)
        region.get_by_text('Telemetry evidence', exact=True).wait_for()
        p.wait_for_function("""(id) => {
            const region = document.querySelector('[aria-label="Cited evidence event #' + id + '"]');
            const header = region?.querySelector('h4');
            const box = header?.getBoundingClientRect();
            const disclosure = region?.querySelector('details');
            const summary = disclosure?.querySelector('summary')?.getBoundingClientRect();
            return document.activeElement === region && disclosure?.open &&
                box?.top >= 0 && box.bottom <= innerHeight &&
                summary?.top >= 0 && summary.bottom <= innerHeight &&
                getComputedStyle(region).borderTopWidth === '2px';
        }""", arg=ident)
        assert region.locator('pre').inner_text() == payload, 'citation payload differs from original timeline'
        check(p)
        return region

    focused = inspect(hypothesis, 'Enter')
    focused.get_by_text('Telemetry evidence', exact=True).click()
    assert not focused.locator('details').evaluate('(el)=>el.open')
    inspect(hypothesis, 'Space')
    focused = inspect(recommendation, 'click')
    focused.get_by_role('button', name='Dismiss evidence').click()
    assert recommendation.evaluate('(el)=>document.activeElement===el'), 'dismiss did not return focus'
    assert not p.locator('.cited-evidence').count()
    print('PASS citation navigation', p.viewport_size, flush=True)


def flows(p,demo,viewport):
    p.get_by_text('SIMULATED DATA',exact=True).wait_for()
    p.get_by_role('button',name='Start scenario').wait_for()
    for scenario in (['db_timeout','memory_pressure','service_cascade'] if viewport=='desktop' else ['memory_pressure']):
        start(p,scenario)
        # ensure the control's latest request is rendered, not a previous enabled run
        p.wait_for_timeout(350)
        p.wait_for_function("() => Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='View incident'&&!b.disabled)")
        incident_id = selected_incident(p)
        p.get_by_role('button', name=re.compile(rf'^#{incident_id} ')).wait_for()
        p.get_by_role('button', name='View incident', exact=True).click()
        assert_open_incident(p, incident_id)
        # The original bug occurs when the same incident is already selected.
        p.get_by_role('button', name='View incident', exact=True).click()
        assert_open_incident(p, incident_id)
        p.get_by_role('button', name=f'Open linked incident #{incident_id}', exact=True).click()
        assert_open_incident(p, incident_id)
        if scenario == 'db_timeout':
            # Resolved filter excludes this open run. Direct opening must work.
            p.locator('select[name="status"]').select_option('resolved')
            p.get_by_role('button', name='Search', exact=True).click()
            p.get_by_role('button', name='View incident', exact=True).click()
            assert_open_incident(p, incident_id)
            p.get_by_text(f'Incident #{incident_id} is outside the current register page or filters.', exact=False).wait_for()
            assert not p.get_by_role('button', name=re.compile(rf'^#{incident_id} ')).count()
        p.get_by_role('button',name='View topology').click()
        p.get_by_role('button',name='Zoom in').click()
        p.get_by_role('button',name='Zoom out').click()
        p.get_by_role('button',name='Reset graph view').click()
        p.get_by_label('Pan topology with arrow keys or drag background').focus()
        p.keyboard.press('ArrowRight')
        p.get_by_role('button',name='Reset graph view').click()
        p.get_by_role('button',name='Worker',exact=False).click()
        p.get_by_text('Worker · observed evidence',exact=True).wait_for()
        check(p)
        if scenario=='memory_pressure': capture(p,('demo' if demo else 'live')+'-topology-'+viewport)
        p.get_by_role('button',name=f'Open linked incident #{incident_id}',exact=True).click()
        assert_open_incident(p, incident_id)
    if viewport=='desktop':
        previous=p.get_by_label('Recent runs').input_value()
        previous_incident = selected_incident(p)
        p.get_by_role('button',name='Replay',exact=True).click()
        p.wait_for_function("(previous)=>{const select=document.querySelector('[aria-label=\"Recent runs\"]');return select&&select.value&&select.value!==previous;}",arg=previous)
        p.wait_for_function("() => Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='View incident'&&!b.disabled)")
        replay_incident = selected_incident(p)
        assert replay_incident != previous_incident
        replay_run = p.get_by_label('Recent runs').input_value()
        p.get_by_role('button',name='Reset run',exact=True).click()
        p.get_by_text('Reset',exact=True).wait_for()
        p.get_by_role('button',name='View incident',exact=True).click()
        assert_open_incident(p, replay_incident)
        p.get_by_label('Recent runs').select_option(previous)
        assert selected_incident(p) == previous_incident
        p.get_by_role('button',name='View incident',exact=True).click()
        assert_open_incident(p, previous_incident)
        p.get_by_label('Recent runs').select_option(replay_run)
        p.get_by_role('button',name='View incident',exact=True).click()
        assert_open_incident(p, replay_incident)
        p.get_by_label('Assignee',exact=True).fill('Demo operator')
        p.get_by_role('button',name='Assign',exact=True).click()
        p.get_by_text('Assignee: Demo operator',exact=True).wait_for()
        p.get_by_role('button',name='Start investigation',exact=True).click()
        p.get_by_role('button',name='Resolve incident',exact=True).wait_for()
        p.get_by_role('button',name='Open analysis').click()
        p.get_by_role('button',name='Request analysis').click()
        p.get_by_text('MOCK RESPONSE · NO MODEL INFERENCE',exact=True).wait_for(timeout=15000)
        verify_citations(p)
        p.get_by_label('Review notes').fill('Reviewed synthetic evidence for this browser check.')
        p.get_by_role('button',name='Accept analysis review').click()
        p.get_by_text('Reviewed synthetic evidence for this browser check.',exact=False).wait_for()
        p.get_by_text('Human review',exact=True).scroll_into_view_if_needed()
        p.screenshot(path=out/(('demo' if demo else 'live')+'-review-desktop.png'),animations='disabled')
        p.get_by_label('Resolution notes').fill('Simulated issue reviewed; no action executed.')
        p.get_by_role('button',name='Resolve incident').click()
        p.get_by_role('button',name='Reopen incident').wait_for()
        navigate(p,'Audit History')
        p.get_by_text('analysis accepted',exact=True).first.wait_for()
        check(p)
    else:
        p.get_by_role('button',name='Open analysis').click()
        p.get_by_role('button',name='Request analysis').click()
        p.get_by_text('MOCK RESPONSE · NO MODEL INFERENCE',exact=True).wait_for(timeout=15000)
        verify_citations(p)
        p.set_viewport_size({'width':440,'height':956})
        verify_citations(p)
        p.set_viewport_size({'width':400,'height':689})
    navigate(p,'AI Evaluation & Benchmarks')
    p.get_by_text('10/10',exact=True).wait_for()
    capture(p,('demo' if demo else 'live')+'-evaluation-'+viewport)
    p.get_by_role('button',name='Deterministic mock').click()
    p.get_by_label('Evaluation case').select_option('ambiguous-traces')
    p.get_by_text('After · abstained',exact=True).wait_for()
    navigate(p,'Live Telemetry')
    p.get_by_role('heading',name='Telemetry records').wait_for()
    p.get_by_role('button',name='Auto refresh: off').click()
    p.get_by_role('button',name='Auto refresh: on').click()
    p.get_by_label('Kind').select_option('metric')
    p.get_by_role('button',name='Search',exact=True).click()
    p.get_by_role('cell',name='metric',exact=True).first.wait_for()
    check(p)
    navigate(p,'Command Center')
    p.get_by_role('heading',name='Incident register').wait_for()
    capture(p,('demo' if demo else 'live')+'-command-'+viewport)
    if viewport=='desktop':
        p.get_by_role('heading',name='Incident register').scroll_into_view_if_needed()
        p.get_by_role('heading',name='Verified benchmark').scroll_into_view_if_needed()
        p.screenshot(path=out/(('demo' if demo else 'live')+'-register-desktop.png'),animations='disabled')
try:
    with sync_playwright() as w:
        browser=w.chromium.launch(executable_path=args.chromium,args=['--no-sandbox'])
        try:
            for demo in [False,True]:
                for viewport,width,height in [('desktop',1440,900),('mobile',400,689)]:
                    p=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=1)
                    errors=[];unexpected=[]
                    p.on('pageerror',lambda e:errors.append(str(e)))
                    p.on('console',lambda m: errors.append(m.text) if m.type=='error' and ('Content Security Policy' in m.text or 'Refused' in m.text) else None)
                    address='http://127.0.0.1:'+str(args.demo_port if demo else args.live_port)
                    def route(r):
                        if not r.request.url.startswith(address+'/') or (demo and '/api/' in r.request.url):
                            unexpected.append(r.request.url);r.abort()
                        else:r.continue_()
                    p.route('**/*',route)
                    p.goto(address)
                    if not demo:
                        p.get_by_text('Connected',exact=True).wait_for()
                        p.get_by_label('Operator token').fill(token)
                        p.get_by_role('button',name='Sign in',exact=True).click()
                    else:p.get_by_text('DETERMINISTIC DEMO',exact=True).wait_for()
                    flows(p,demo,viewport)
                    assert not errors,errors
                    assert not unexpected,unexpected
                    print('PASS', 'demo' if demo else 'live', viewport,flush=True)
                    p.close()
        finally:browser.close()
except Exception as e:
    # Playwright errors may contain fill arguments. Report the exception type only.
    line = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == __file__]
    raise SystemExit("Phase 7 browser check failed: "+type(e).__name__+" at lines "+str(line)) from None
