const accountForm = document.getElementById('account-form');
const accountType = accountForm.elements.role;

function updateAccountFields() {
  for (const group of accountForm.querySelectorAll('[data-account-roles]')) {
    const visible = group.dataset.accountRoles.split(' ').includes(accountType.value);
    group.hidden = !visible;
    for (const field of group.querySelectorAll('input, select')) field.disabled = !visible;
  }
}

accountType.addEventListener('change', updateAccountFields);
updateAccountFields();
