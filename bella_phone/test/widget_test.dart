import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:bella_phone/main.dart';
import 'package:bella_phone/services/storage_service.dart';

void main() {
  testWidgets('BellaPhoneApp smoke test', (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues({});
    await StorageService().init();

    await tester.pumpWidget(const BellaPhoneApp());

    expect(find.text('Bella AI'), findsOneWidget);
    expect(find.text('Chat'), findsOneWidget);
    expect(find.text('Memories'), findsOneWidget);
  });
}
