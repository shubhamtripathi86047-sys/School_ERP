const byId = id => document.getElementById(id);
const view = byId('view');
const dialog = byId('dialog');
const editor = byId('editor');
const names = {dashboard:'Overview', students:'Students', attendance:'Attendance', fees:'Fees', exams:'Exams'};
const today = new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const displayDate = value => new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeZone:'UTC'}).format(new Date(value));
const money = amount => new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:2,minimumFractionDigits:0}).format(amount / 100);
const safe = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const page = () => Object.hasOwn(names, location.hash.slice(1)) ? location.hash.slice(1) : 'dashboard';
let day = today;
let records;
let form;
let loading = 0;
byId('today').textContent = displayDate(today);
byId('today').dateTime = today;

async function api(path, data) {
  const response = await fetch('/api/' + path, data === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json','X-CSRFToken':editor.elements.csrfmiddlewaretoken.value}, body:JSON.stringify(data),
  });
  if (response.redirected) {
    location.assign(response.url);
    throw new Error('Sign in to continue.');
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function notice(message = '', error = false) {
  const element = byId('notice');
  element.hidden = !message;
  element.textContent = message;
  element.classList.toggle('error', error);
}

async function refresh() {
  const request = ++loading;
  const currentDay = page() === 'attendance' ? day : today;
  try {
    const result = await api('records?day=' + encodeURIComponent(currentDay));
    if (request !== loading) return;
    records = result;
    render();
  } catch (error) {
    if (request === loading) notice(error.message, true);
  }
}

function table(headers, rows, empty = 'No records yet.') {
  return `<div class="table-wrap"><table><thead><tr>${headers.map(h => `<th scope="col">${h}</th>`).join('')}</tr></thead>
    <tbody>${rows || `<tr><td colspan="${headers.length}">${empty}</td></tr>`}</tbody></table></div>`;
}
function heading(title, description, action, label) {
  return `<div class="page-head"><div><h1>${title}</h1><p>${description}</p></div>${action ? `<button class="primary" data-action="${action}">${label}</button>` : ''}</div>`;
}
const row = (...cells) => '<tr>' + cells.map(cell => '<td>' + cell + '</td>').join('') + '</tr>';
const button = (action,label,id) => `<button class="quiet" data-action="${action}" data-id="${id}">${label}</button>`;

function dashboard() {
  const {students, attendance, fees, exams} = records;
  const upcoming = exams.filter(exam => exam.day >= today);
  const due = fees.filter(fee => !fee.paid).reduce((sum, fee) => sum + fee.amount, 0);
  const statuses = ['Present','Late','Absent','Unmarked'];
  const counts = statuses.map(status => status === 'Unmarked' ? students.length - attendance.length : attendance.filter(record => record.status === status).length);
  const metrics = [
    ['♙', 'Students', students.length, '#students'],
    ['✓', 'Present today', counts[0], '#attendance'],
    ['₹', 'Outstanding fees', money(due), '#fees'],
    ['▤', 'Upcoming exams', upcoming.length, '#exams'],
  ];
  return `<section class="dashboard-banner"><div><h1>School overview</h1>
      <p>Check student attendance, fee balances and exam schedules.</p>
      <div class="banner-actions"><a class="site-button site-button--solid" href="#attendance">Mark attendance <span aria-hidden="true">↗</span></a>
      <a class="site-button site-button--outline" href="${safe(view.dataset.modulesUrl)}">Browse modules</a></div>
    </div><div class="banner-summary"><strong>${attendance.length} / ${students.length}</strong><span>Attendance records today</span></div></section>
    <div class="metrics">${metrics.map(([icon,label,value,link]) => `<a class="metric dashboard-metric" href="${link}"><span class="metric-top"><i aria-hidden="true">${icon}</i><span aria-hidden="true">↗</span></span><strong>${value}</strong><span>${label}</span></a>`).join('')}</div>
    <div class="dashboard-grid"><section class="panel"><div class="section-head"><h2>Today's attendance</h2><a class="quiet" href="#attendance">Open register</a></div>
    <div class="chart">${statuses.map((status,i) => `<div><div class="bar-label"><span>${status}</span><strong>${counts[i]}</strong></div><div class="track"><span class="fill" style="width:${students.length ? 100 * counts[i] / students.length : 0}%"></span></div></div>`).join('')}</div></section>
    <section class="panel"><div class="section-head"><h2>Upcoming exams</h2><a class="quiet" href="#exams">View schedule</a></div>${upcoming.slice(0,4).map(exam => `<div class="exam-row"><div><b>${safe(exam.subject)}</b><small>${safe(exam.title)} · Class ${safe(exam.grade)}</small></div><time datetime="${exam.day}">${displayDate(exam.day)}</time></div>`).join('') || '<p>No upcoming exams.</p>'}</section></div>`;
}

function studentRows(query = '') {
  const matches = records.students.filter(student => [student.name, student.admission, student.grade].some(value => value.toLowerCase().includes(query.trim().toLowerCase())));
  return table(['Student','Admission no.','Class','Guardian','Phone','Action'], matches.map(student => row(
    '<strong>' + safe(student.name) + '</strong>', safe(student.admission), safe(student.grade), safe(student.guardian), safe(student.phone || '—'), `<a class="quiet" href="${safe(student.record_url)}">Record</a> ${button('edit-student','Edit',student.id)}`,
  )).join(''), 'No matching students.');
}
function attendancePage() {
  const attendance = new Map(records.attendance.map(record => [record.student,record.status]));
  return heading('Attendance','View and record daily attendance.') + `<section class="panel"><div class="toolbar"><label>Date <input id="day" type="date" value="${day}"></label><div class="face-actions">${view.dataset.faceUrl ? `<a class="quiet" href="${safe(view.dataset.faceUrl)}">Face attendance</a>` : ''}<button class="primary" data-action="save-attendance">Save attendance</button></div></div>` +
    table(['Student','Admission no.','Class','Status'], records.students.map(student => row(safe(student.name),safe(student.admission),safe(student.grade),
      `<select data-student="${student.id}" aria-label="Attendance for ${safe(student.name)}">${['','Present','Absent','Late'].map(status => `<option value="${status}" ${status === (attendance.get(student.id) || '') ? 'selected' : ''} ${!status ? 'disabled' : ''}>${status || 'Unmarked'}</option>`).join('')}</select>`,
    )).join('')) + '</section>';
}
function render() {
  const current = page();
  byId('crumb').textContent = names[current];
  document.querySelectorAll('nav a').forEach(link => {
    if (link.hash === '#' + current) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  switch (current) {
    case 'dashboard': view.innerHTML = dashboard(); break;
    case 'students':
      view.innerHTML = heading('Students','Manage admissions and guardian details.','add-student','+ Add student') +
        '<section class="panel"><div class="toolbar"><input id="search" type="search" aria-label="Search students" placeholder="Search name, admission no. or class"></div><div id="student-list">' + studentRows() + '</div></section>';
      break;
    case 'attendance': view.innerHTML = attendancePage(); break;
    case 'fees': {
      const students = new Map(records.students.map(student => [student.id, student.name]));
      view.innerHTML = heading('Fees','Track fee charges and record payments.','add-fee','+ Add charge') + '<section class="panel">' +
        table(['Student','Charge','Due date','Amount','Status','Action'],records.fees.map(fee => row(safe(students.get(fee.student)),safe(fee.title),displayDate(fee.due),money(fee.amount),
          fee.paid ? '<span class="tag paid">Paid</span>' : '<span class="tag due">Unpaid</span>',fee.paid ? '—' : button('pay','Mark paid',fee.id))).join('')) + '</section>';
      break;
    }
    case 'exams':
      view.innerHTML = heading('Exams','Schedule school assessments by class and subject.','add-exam','+ Schedule exam') + '<section class="panel">' +
        table(['Exam','Class','Subject','Date'], records.exams.map(exam => row(safe(exam.title),safe(exam.grade),safe(exam.subject),displayDate(exam.day))).join('')) + '</section>';
      break;
  }
}

function openForm(title, endpoint, fields, existing = {}) {
  form = {endpoint, id: existing.id};
  byId('form-title').textContent = title;
  byId('form-error').hidden = true;
  byId('fields').innerHTML = fields.map(([name,label,type = 'text',optional = false]) => {
    const control = type === 'student' ? '<select name="student" required><option value="">Choose student</option>' +
      records.students.map(student => `<option value="${student.id}">${safe(student.name)} · ${safe(student.admission)}</option>`).join('') + '</select>' :
      `<input name="${name}" type="${type}" value="${safe(existing[name] ?? (type === 'date' ? today : ''))}" ${type === 'number' ? 'min="0.01" max="1000000" step="0.01"' : 'maxlength="100"'} ${optional ? '' : 'required'}>`;
    return '<label>' + label + control + '</label>';
  }).join('');
  dialog.showModal();
}
const studentFields = [['name','Full name'],['admission','Admission number'],['grade','Class and section'],['guardian','Guardian name'],['phone','Phone','tel',true]];
byId('close').addEventListener('click', () => dialog.close());
editor.addEventListener('submit', async event => {
  event.preventDefault();
  const submit = editor.querySelector('[type="submit"]');
  const data = Object.fromEntries(new FormData(editor));
  delete data.csrfmiddlewaretoken;
  if (form.id !== undefined) data.id = form.id;
  if (form.endpoint === 'fees') {
    data.student = Number(data.student);
    data.amount = Math.round(Number(data.amount) * 100);
  }
  submit.disabled = true;
  try {
    await api(form.endpoint,data);
    dialog.close();
    notice('Record saved.');
    await refresh();
  } catch (error) {
    byId('form-error').textContent = error.message;
    byId('form-error').hidden = false;
  } finally {
    submit.disabled = false;
  }
});
view.addEventListener('input', event => {
  if (event.target.id === 'search') byId('student-list').innerHTML = studentRows(event.target.value);
});
view.addEventListener('change', event => {
  if (event.target.id !== 'day' || !event.target.value) return;
  day = event.target.value;
  view.querySelectorAll('button, select').forEach(control => control.disabled = true);
  refresh();
});
view.addEventListener('click', async event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  const id = Number(control.dataset.id);
  const action = control.dataset.action;
  if (action === 'add-student') return openForm('Add student','students',studentFields);
  if (action === 'edit-student') return openForm('Edit student','students',studentFields,records.students.find(student => student.id === id));
  if (action === 'add-fee') return openForm('Add fee charge','fees',[['student','Student','student'],['title','Charge name'],['amount','Amount (INR)','number'],['due','Due date','date']]);
  if (action === 'add-exam') return openForm('Schedule exam','exams',[['title','Exam name'],['grade','Class and section'],['subject','Subject'],['day','Exam date','date']]);
  control.disabled = true;
  try {
    if (action === 'pay') {
      await api('fee-payment',{id});
      notice('Payment recorded.');
    } else if (action === 'save-attendance') {
      const entries = Array.from(view.querySelectorAll('[data-student]'))
        .filter(select => select.value).map(select => ({student:Number(select.dataset.student),status:select.value}));
      if (!entries.length) return notice('Select an attendance status for at least one student.',true);
      await api('attendance',{day,entries});
      notice('Attendance saved.');
    }
    await refresh();
  } catch (error) {
    notice(error.message,true);
  } finally {
    control.disabled = false;
  }
});
window.addEventListener('hashchange', () => {
  notice();
  view.innerHTML = '<p>Loading…</p>';
  refresh();
});
refresh();

