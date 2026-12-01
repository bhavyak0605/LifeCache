import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:lifecache/app.dart';

void main() {
  testWidgets('LifeCache app renders onboarding experience', (WidgetTester tester) async {
    await tester.pumpWidget(
      const ProviderScope(
        child: LifeCacheApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Organize your memories'), findsOneWidget);
    expect(find.text('Continue'), findsOneWidget);

    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(find.text('Reconstruct your experiences'), findsOneWidget);

    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(find.text('Ask questions about your past'), findsOneWidget);
    expect(find.text('Get Started'), findsOneWidget);
  });
}
