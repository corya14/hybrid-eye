"""Optional offline rendering checks with a temporary Chrome profile."""
import html
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


CHROME = (shutil.which("google-chrome") or shutil.which("chromium") or
          "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

# Use the actual page and render functions, without contacting either server.
CHECK = """
<script>
try {
 const check=(ok,message)=>{if(!ok)throw Error(message)}
 const count=selector=>document.querySelectorAll(selector).length
 const settings=$('#settings'),button=$('#settings-button')
 check(!settings.matches(':popover-open')&&!$('#range').offsetWidth&&!$('.toolbar').offsetHeight,'initial Overview')
 const top=$('main').getBoundingClientRect().top
 button.click()
 check(settings.matches(':popover-open')&&settings.scrollWidth<=settings.clientWidth,'settings width')
 check(settings.getBoundingClientRect().right<=innerWidth&&$('main').getBoundingClientRect().top===top,'floating panel')
 check(['dark','palette','refresh','range'].every(id=>settings.querySelector('#'+id).offsetWidth),'settings controls')
 button.click()
 check(!settings.matches(':popover-open'),'settings close')
 $('#status').textContent='● Live · 10:30:30 AM'
 renderEngine({state:'ready',active:1,queued:0,tok_s:120,prefill_tok_s:800,sampled_at:1})
 const row={input:60,output:20,reasoning:15,write:5,read:900,total:1000,steps:1}
 const empty=Object.fromEntries(Object.keys(row).map(k=>[k,0]))
 const agent={...row,agent:'worker',route:'local',tokens:1000,generated:35}
 const interval={start:100,end:200,local:1000,astra:0,other:0,reads:{local:900,astra:0,other:0},
                 detail:{input:60,output:20,reasoning:15,write:5}}
 const d={routes:{local:row,astra:empty,other:empty},sessions:1,prompts:1,subagents:0,
          generated:{local:35,astra:0,other:0},generationDetail:{local:{output:20,reasoning:15}},
          active:{count:1,withoutReads:[agent]},efforts:{available:true,items:[
            {number:1,start:100,end:200,status:'complete',agents:[agent]}]}}
 for(const [range,n] of Object.entries({hour:13,day:25,week:8})){
  button.click()
  const choice=$('#'+range)
  choice.click()
  check(period===range&&choice.getAttribute('aria-pressed')==='true','range selection')
  button.click()
  check(!$('.toolbar').offsetHeight,'no range row on Overview')
  setView('breakdown')
  check($('#current-range').offsetWidth&&$('#current-range').textContent==={hour:'Last hour',day:'Last 24 hours',week:'Last 7 days'}[range],'breakdown range')
  setView('overview')
  document.documentElement.dataset.mode=range==='day'?'light':'dark'
  d.bars=Array(n).fill(interval)
  d.bars[1]={...interval,local:920,astra:60,detail:{input:45,output:20,reasoning:10,write:5}}
  renderOverview(d)
  if(innerWidth===1280)check($('main').getBoundingClientRect().bottom<=720,'compact layout')
  check(!$('main .other')&&$('.ring').textContent==='100.0%','empty route or share')
  check($('.summary .speed').textContent==='100'&&$('.summary .reuse').textContent.includes('900'),'usage')
  check($('.summary .mix-rail span').style.width==='60%'&&count('.summary .mix-key')===4,'mix')
  check(!$('.chart')&&count('.activity article')===2,'compact Overview')
  check(count('.activity article:first-child .mix-key')===2,'generation')
  if(innerWidth===1280)check($('.activity article').offsetWidth>400,'wider generation panel')
  check(!$('.agent .mix'),'collapsed')
  $('#session-detail').focus()
  $('#session-detail').click()
  renderOverview(d)
  check($('.agent .reuse')&&!$('.agent.new')&&document.activeElement.id==='session-detail','refresh')
  const tones=selector=>Array.from($(selector).querySelectorAll('.mix-rail span'),
                                   el=>getComputedStyle(el).backgroundColor)
  const seen=new Set()
  const astraColors={
   Purple:['#b398ff','#6840bc'],Fire:['#ff8764','#b52d10'],Gold:['#ffd05c','#855b00'],
   Orange:['#ffab5e','#a63f00'],Rose:['#ff91bb','#ad205d']
  }
  for(const option of palette.options){
   appearance.palette=option.value
   const primary=option.text.split(' & ')[0]
   const expected=astraColors[primary][appearance.mode==='light'?1:0]
   check(getComputedStyle(document.documentElement).getPropertyValue('--astra').trim()===expected,'Astra first: '+primary)
   const local=tones('.agent'), combined=tones('.summary')
   check(new Set(local).size===4&&new Set(combined).size===4,'distinct token shades')
   check(local[0]===getComputedStyle($('.agent .local')).color,'local palette')
   check(tones('.activity article:last-child .mix[data-route=astra]')[0]===
         getComputedStyle($('.strip .astra')).color,'astra palette')
   check(local[1]===getComputedStyle($('.agent .mix-key:nth-child(2)'),'::before').backgroundColor,'matching key')
   check(combined[0]!==local[0],'combined palette')
   seen.add(combined[0])
  }
  check(seen.size===palette.options.length,'live palette switch')
  check(document.documentElement.scrollWidth<=innerWidth,'overflow')
  $('#session-detail').click()
  renderBreakdown(d)
  check(count('.by-type .bar')===n&&count('.bar:first-child span')===4,'type intervals')
  check($('.bar .input').style.height==='60%'&&$('.bar .write').style.height==='5%','type heights')
  check($('.reads .ring').textContent==='90.0%'&&!$('.bar .read'),'inclusive cache share')
  const chartColors=new Set()
  for(const option of palette.options){
   appearance.palette=option.value
   const colors=Array.from(document.querySelectorAll('.bar:first-child span'),s=>getComputedStyle(s).backgroundColor)
   check(new Set(colors).size===4&&colors.join()===tones('#tip').join(),'type colors')
   check(colors.every(c=>new Set(c.match(/[0-9]+/g)).size===1),'grayscale stacks')
   chartColors.add(colors.join())
  }
  check(chartColors.size===1,'type colors independent of palette')
  $('.bar:nth-child(2)').dispatchEvent(new MouseEvent('mouseenter'))
  check($('#tip .mix-key b').textContent==='45'&&$('#tip .row b').textContent==='80 tokens','type hover')
  check(count('#tip .mix-key')===4&&!/Local|Astra/.test($('#tip').textContent),'types only')
  $('.bar').focus()
  renderBreakdown(d)
  check(document.activeElement===$('.bar')&&$('#tip .mix-key b').textContent==='60','breakdown refresh')
  $('.chart button[data-mode=route]').click()
  renderBreakdown(d)
  check(document.activeElement===$('.chart button[data-mode=route][aria-pressed=true]'),'mode and focus survive refresh')
  check(count('.bar')===n&&$('.bar .local').offsetHeight>0&&!$('.bar .other'),'route chart')
  $('.bar:nth-child(2)').dispatchEvent(new MouseEvent('mouseenter'))
  check(count('#tip .mix-key')===2&&!/Input|Output|Reasoning|Cache/.test($('#tip').textContent),'routes only')
  check($('#tip .mix-key b').textContent==='20 · 25.0%'&&$('#tip .mix-rail span').style.width==='25%','local hover')
  check($('#tip .mix-key:last-child b').textContent==='60 · 75.0%','Astra hover')
  for(const option of palette.options){
   appearance.palette=option.value
   const colors=tones('#tip')
   check(colors[0]===getComputedStyle($('.bar .local')).backgroundColor&&
         colors[1]===getComputedStyle($('.bar .astra')).backgroundColor,'route colors')
  }
  renderOverview(d)
  renderBreakdown(d)
  check($('.bar .local'),'retain mode across tabs')
  $('.chart button[data-mode=type]').click()
  check(document.documentElement.scrollWidth<=innerWidth,'breakdown overflow')
 }
 renderBreakdown(d)
 check(count('th')===4&&!$('.reads .other'),'empty breakdown')
 renderEfforts(d)
 check(!$('.strip .other'),'empty effort')
 $('.effort').open=true
 check(count('.effort-agents .mix[data-route=local] .mix-key')===4,'effort mix')
 check($('.effort-agents .mix-rail span').style.width==='60%'&&$('.effort-agents .reuse').textContent.includes('900'),'effort reads')
 check(document.documentElement.scrollWidth<=innerWidth,'effort overflow')
 d.efforts.items[0].agents.push({...agent,route:'other'})
 renderEfforts(d)
 check($('.strip .other').style.width==='50%','effort share')
 d.efforts.items[0].agents[1]={agent:'worker',route:'other',tokens:100,read:100,generated:0}
 renderEfforts(d)
 check($('.strip .other').style.width==='0%'&&$('.strip .local').style.width==='100%','read-only effort')
 check($('.effort-agents [data-route=other] .reuse')&&!$('.effort-agents [data-route=other] .mix-rail'),'legacy effort')
 d.routes.other={...empty,read:100,total:100}
 renderBreakdown(d)
 check(count('th')===5&&$('.reads .other'),'reads only')
 renderOverview(d)
 check($('.strip .other')&&!$('.activity article:first-child .other'),'independent windows')
 renderBreakdown(d)
 $('.chart button[data-mode=route]').click()
 check(!$('#tip').textContent.includes('Other'),'no read-only route in interval')
 d.bars[0]={...interval,other:100}
 d.generated.other=35
 renderOverview(d)
 check($('.activity article:first-child .other'),'nonempty generation route')
 renderBreakdown(d)
 $('.bar').click()
 check($('#tip').textContent.includes('Other')&&$('#tip .mix-key:last-child b').textContent==='100 · 50.0%','nonempty interval route')
 $('.chart button[data-mode=type]').click()
 d.active=null
 d.routes={astra:empty,local:empty,other:empty}
 d.bars=[{...interval,local:0,reads:{local:0,astra:0,other:0},detail:{input:0,output:0,reasoning:0,write:0}}]
 renderBreakdown(d)
 check($('.reads .ring').textContent==='—'&&$('.bar .input').style.height==='0%','zero traffic')
 renderOverview(d)
 check(!$('#session-detail')&&$('.ring').textContent==='—','unavailable')
 d.active={count:0,withoutReads:[]}
 renderOverview(d)
 check($('.agents').textContent.includes('No active'),'empty')
 for(const tab of ['efforts','basalt','breakdown','overview']){
  setView(tab)
  if(tab==='basalt'){
   renderEngine(null)
   check($('#rates').textContent.includes('Basalt API')&&$('#requests').hidden,'Basalt unavailable')
   const snapshot={state:'idle',active:0,queued:0,tok_s:0,prefill_tok_s:0,sampled_at:1,recent:[]}
   renderEngine(snapshot)
   check($('#recent').textContent.includes('No finished requests'),'Basalt empty')
   renderEngine({...snapshot,state:'generating',active:1,tok_s:100,
                 recent:[{time:1,slot:0,prompt_tokens:60,reused:10,output_tokens:8}]})
   check($('#rates').textContent.includes('generating')&&$('#recent tbody td:nth-child(3)').textContent==='50','Basalt active')
   renderEngine({state:'disabled'})
   check($('#rates').textContent.includes('Not configured')&&$('#requests').hidden,'Basalt disabled')
  }
  const hidden=tab==='efforts'||tab==='basalt'
  check(Boolean($('.toolbar').offsetHeight)===(tab!=='overview'),'title row '+tab)
  check($('#range').hidden===hidden&&$('#current-range').hidden===hidden,'range scope '+tab)
 }
 parent.document.title+=' PASS-'+innerWidth
} catch(error){parent.document.title+=' FAIL-'+innerWidth+': '+error.message}
</script>
"""


@unittest.skipUnless(Path(CHROME).is_file(), "Chrome not installed")
class Overview(unittest.TestCase):
    def test_token_mix_and_route_visibility(self):
        page = (Path(__file__).resolve().parents[1] / "index.html").read_text()
        page = page.replace("<script>", "<script>window.fetch=()=>new Promise(()=>{});", 1)
        source = html.escape(page.replace("</html>", CHECK + "</html>"))
        widths = (360, 768, 1280)
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "overview.html"
            fixture.write_text("<title>Checks</title>" + "".join(
                f'<iframe width="{width}" height="720" srcdoc="{source}"></iframe>' for width in widths))
            result = subprocess.run(
                [CHROME, "--headless", "--disable-background-networking", "--no-first-run",
                 f"--user-data-dir={tmp}/profile", "--dump-dom", fixture.as_uri()],
                timeout=30, check=True, capture_output=True, text=True)
            title = result.stdout.partition("<title>")[2].partition("</title>")[0]
            for width in widths:
                self.assertIn(f"PASS-{width}", title)
