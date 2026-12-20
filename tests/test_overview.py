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
  renderOverview(d)
  if(innerWidth===1280)check($('main').getBoundingClientRect().bottom<=720,'compact layout')
  check(!$('main .other')&&$('.ring').textContent==='100.0%','empty route or share')
  check($('.summary .speed').textContent==='100'&&$('.summary .reuse').textContent.includes('900'),'usage')
  check($('.summary .mix-rail span').style.width==='60%'&&count('.summary .mix-key')===4,'mix')
  check(count('.activity article:nth-child(2) .mix-key')===2,'generation')
  $('.bar').click()
  check($('.bar .local').offsetHeight>0,'bar height')
  check(count('#tip .mix-key')===4&&!$('#tip .reuse'),'interval')
  check(!$('.agent .mix'),'collapsed')
  $('#session-detail').focus()
  $('#session-detail').click()
  renderOverview(d)
  check($('.agent .reuse')&&!$('.agent.new')&&document.activeElement.id==='session-detail','refresh')
  const tones=selector=>Array.from($(selector).querySelectorAll('.mix-rail span'),
                                   el=>getComputedStyle(el).backgroundColor)
  const seen=new Set()
  for(const option of palette.options){
   appearance.palette=option.value
   const local=tones('.agent'), combined=tones('.summary')
   check(new Set(local).size===4&&new Set(combined).size===4,'distinct token shades')
   check(local[0]===getComputedStyle($('.agent .local')).color,'local palette')
   check(tones('.activity article:last-child .mix[data-route=astra]')[0]===
         getComputedStyle($('.strip .astra')).color,'astra palette')
   check(local[1]===getComputedStyle($('.agent .mix-key:nth-child(2)'),'::before').backgroundColor,'matching key')
   check(combined.join()===tones('#tip').join()&&combined[0]!==local[0],'combined palette')
   seen.add(combined[0])
  }
  check(seen.size===palette.options.length,'live palette switch')
  check(document.documentElement.scrollWidth<=innerWidth,'overflow')
  $('#session-detail').click()
 }
 renderBreakdown(d)
 check(count('th')===4&&!$('.reads .other'),'empty breakdown')
 renderEfforts(d)
 check(!$('.strip .other'),'empty effort')
 d.efforts.items[0].agents.push({...agent,route:'other'})
 renderEfforts(d)
 check($('.strip .other').style.width==='50%','effort share')
 d.efforts.items[0].agents[1]={agent:'worker',route:'other',tokens:100,read:100,generated:0}
 renderEfforts(d)
 check($('.strip .other').style.width==='0%'&&$('.strip .local').style.width==='100%','read-only effort')
 d.routes.other={...empty,read:100,total:100}
 renderBreakdown(d)
 check(count('th')===5&&$('.reads .other'),'reads only')
 renderOverview(d)
 check($('.strip .other')&&!$('#tip .other')&&!$('.activity article:nth-child(2) .other'),'independent windows')
 d.bars[0]={...interval,other:100}
 d.generated.other=35
 renderOverview(d)
 check($('#tip .other')&&$('.activity article:nth-child(2) .other'),'nonempty route')
 d.active=null
 d.routes={astra:empty,local:empty,other:empty}
 renderOverview(d)
 check(!$('#session-detail')&&$('.ring').textContent==='—','unavailable')
 d.active={count:0,withoutReads:[]}
 renderOverview(d)
 check($('.agents').textContent.includes('No active'),'empty')
 for(const tab of ['efforts','basalt','breakdown','overview']){
  setView(tab)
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
