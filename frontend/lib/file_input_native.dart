import 'package:flutter/services.dart';

Future<(String,Uint8List)?> chooseTextFile() async {
  const channel=MethodChannel('edu.alderwick/documents');
  final file=await channel.invokeMapMethod<String,dynamic>('choose');
  if(file==null)return null;
  return (file['name'] as String,file['bytes'] as Uint8List);
}

Future<void> saveDocument(String name,String mime,Uint8List bytes) async {
  const channel=MethodChannel('edu.alderwick/documents');
  await channel.invokeMethod('save',{'name':name,'mime':mime,'bytes':bytes});
}
