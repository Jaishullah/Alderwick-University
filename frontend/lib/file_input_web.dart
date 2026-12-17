import 'dart:async';
import 'dart:html' as html;
import 'dart:typed_data';

Future<(String, Uint8List)?> chooseTextFile() async {
  final input = html.FileUploadInputElement()..accept = '.txt,.pdf,.jpg,.jpeg,.png';
  final selection = Completer<html.File?>();
  input.onChange.first.then((_) {
    if (!selection.isCompleted) selection.complete(input.files?.first);
  });
  input.addEventListener('cancel', (_) {
    if (!selection.isCompleted) selection.complete(null);
  });
  input.click();
  final file = await selection.future;
  if (file == null) return null;
  if (file.size > 1048576) throw const FormatException('Choose a document under 1 MiB.');
  final reader = html.FileReader()..readAsArrayBuffer(file);
  await reader.onLoadEnd.first;
  if(reader.error != null) throw const FormatException('Unable to read the file.');
  return (file.name, reader.result as Uint8List);
}

Future<void> saveDocument(String name,String mime,Uint8List bytes) async {
  final blob=html.Blob([bytes],mime);
  final url=html.Url.createObjectUrlFromBlob(blob);
  html.AnchorElement(href:url)..download=name..click();
  Timer(const Duration(seconds:10),()=>html.Url.revokeObjectUrl(url));
}
