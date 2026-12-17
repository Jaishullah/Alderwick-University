const copySelect = document.querySelector('#desk-copy');
const setAction = () => { copySelect.form.action = '/library/' + copySelect.value + '/'; };
copySelect.addEventListener('change', setAction);
setAction();
