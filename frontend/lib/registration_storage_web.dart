import 'dart:html' as html;

const _key = 'alderwick.registration-view';

String? readRegistrationView() {
  try {
    return html.window.sessionStorage[_key];
  } on html.DomException {
    return null;
  }
}

void writeRegistrationView(String? value) {
  try {
    if (value == null) {
      html.window.sessionStorage.remove(_key);
    } else {
      html.window.sessionStorage[_key] = value;
    }
  } on html.DomException {
    // The current route can still keep its state when storage is unavailable.
  }
}
