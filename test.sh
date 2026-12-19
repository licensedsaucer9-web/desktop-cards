#!/bin/sh
# Runs every card's tests the same way, then lints the QML.
#   cards/<card>/tests/   Python tests: the producer (parsers, JSON) and a contract test that the card's QML only
#                         reads fields the producer prints. Network and the desktop are never touched.
#   qmllint               syntax and binding errors in shell.qml, common/ and every card (the noisy style checks
#                         are off: they flag every Quickshell type). Skipped with a note if qmllint is missing.
#   common/layout/tests/  QML tests of the column layout (qmltestrunner, offscreen). Skipped likewise.
cd "$(dirname "$0")" || exit 1
status=0
for card in cards/*/; do
  card=${card%/}
  echo "== $card"
  (cd "$card" && PYTHONPATH=. python3 -B -m unittest discover -s tests -p "test_*.py") || status=1
done
QMLLINT=$(command -v qmllint || ls /usr/lib/qt6/bin/qmllint 2>/dev/null)
if [ -n "$QMLLINT" ]; then
  echo "== qmllint"
  "$QMLLINT" -I /usr/lib/qt6/qml -I . --unqualified disable --block-scope-var-declaration disable \
    --import disable --uncreatable-type disable --unresolved-type disable \
    shell.qml common/*.qml common/layout/*.qml common/layout/tests/*.qml cards/*/*.qml && echo "qmllint ok" || status=1
else
  echo "== qmllint not installed: QML not linted"
fi
QMLTEST=$(command -v qmltestrunner || ls /usr/lib/qt6/bin/qmltestrunner 2>/dev/null)
if [ -n "$QMLTEST" ]; then
  echo "== qmltestrunner"
  QT_QPA_PLATFORM=offscreen "$QMLTEST" -input common/layout/tests || status=1
else
  echo "== qmltestrunner not installed: column layout not tested"
fi
exit $status
