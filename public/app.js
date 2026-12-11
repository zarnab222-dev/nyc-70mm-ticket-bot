const byId=id=>document.getElementById(id);
const release=Date.parse('2027-02-19T05:00:00Z');
function tick(){const m=Math.max(0,Math.floor((release-Date.now())/60000));byId('days').textContent=Math.floor(m/1440);byId('hours').textContent=Math.floor(m/60)%24;byId('minutes').textContent=m%60}
function officialUrl(value){try{const u=new URL(value);return u.protocol==='https:'&&['www.imax.com','www.amctheatres.com','www.regmovies.com','www.fandango.com','tickets.fandango.com','www.atomtickets.com'].includes(u.hostname)?u.href:null}catch{return null}}
async function status(manual=false){const button=byId('refresh');if(manual){button.disabled=true;button.textContent='Checking…'}try{
const response=await fetch('/api/status',{cache:'no-store'});if(!response.ok)throw Error();
const s=await response.json();const link=officialUrl(s.bookingUrl);const book=byId('book');
byId('status').textContent=s.title;byId('detail').textContent=s.detail;byId('checked').textContent='Checked '+s.checked;
book.hidden=!(s.state==='on_sale'&&link);if(book.hidden)book.removeAttribute('href');else book.href=link;
if(manual)button.textContent='Status refreshed';
}catch{if(manual)button.textContent='Could not refresh'}finally{if(manual)setTimeout(()=>{button.disabled=false;button.textContent='Refresh status'},1600)}}
tick();setInterval(tick,30000);status();setInterval(status,300000);
byId('refresh').addEventListener('click',()=>status(true));

function setupEmailAlert(){
  const invite=new URLSearchParams(location.hash.slice(1));
  const inbox=invite.get('email'), code=invite.get('watch');
  if(!inbox || !code || !/^[a-z0-9.+_-]+@gmail\.com$/i.test(inbox) || !/^[a-f0-9]{24}$/.test(code))return;
  const subject='Williamsburg ticket alarm '+code;
  const body='Email me when tickets go on sale. I want one email to this address when a matching Williamsburg Cinemas screening is bookable.';
  const link=byId('email-alert');
  link.href='mailto:'+inbox+'?subject='+encodeURIComponent(subject)+'&body='+encodeURIComponent(body);
  link.hidden=false;byId('email-note').hidden=false;
}
setupEmailAlert();
