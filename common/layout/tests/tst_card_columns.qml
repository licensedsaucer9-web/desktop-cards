import QtQuick
import QtTest
import ".."

Item {
    width: 1000
    height: 1000

    // Columns are 100 wide with a gap of 10; the groups mirror the desktop's: five cards right, two left.
    CardColumns {
        id: board
        width: 340
        height: 1000
        columnWidth: 100
        gap: 10
        groups: [[a, b, c], [d]]

        Item { id: a; implicitHeight: 100 }
        Item { id: b; implicitHeight: 200 }
        Item { id: c; implicitHeight: 300 }
        Item { id: d; implicitHeight: 150 }
    }

    TestCase {
        name: "CardColumns"
        when: windowShown

        function init() {
            board.height = 1000
            a.implicitHeight = 100
            b.visible = true
        }

        function at(card) {
            return [card.x, card.y]
        }

        function test_everything_fits() {
            compare(board.columns, 2)
            compare(board.usedWidth, 210)
            compare(at(c), [240, 700])
            compare(at(b), [240, 490])
            compare(at(a), [240, 380])
            compare(at(d), [130, 850])
            compare(a.width, 100)
        }

        function test_exact_fit_does_not_overflow() {
            board.height = 620
            compare(at(a), [240, 0])
        }

        function test_top_card_moves_on_top_of_next_column() {
            board.height = 600
            compare(board.columns, 2)
            compare(at(d), [130, 450])
            compare(at(a), [130, 340])
            compare(at(b), [240, 90])
        }

        function test_growing_card_pushes_over_and_back() {
            board.height = 700
            compare(at(a), [240, 80])
            a.implicitHeight = 200
            compare(at(a), [130, 340])
            a.implicitHeight = 100
            compare(at(a), [240, 80])
        }

        function test_overflow_cascades_into_new_columns() {
            board.height = 305
            compare(board.columns, 4)
            compare(c.x, 240)
            compare(d.x, 130)
            compare(b.x, 20)
            compare(a.x, -90)
        }

        function test_hidden_card_closes_the_gap() {
            b.visible = false
            compare(at(a), [240, 590])
        }

        function test_oversized_card_gets_its_own_column() {
            const result = board.pack([[50, 500, 50]], 200, 10)
            compare(result.columns, 3)
            compare(result.spots[0][1], { column: 1, bottom: 0 })
            compare(result.spots[0][0], { column: 2, bottom: 0 })
        }

        function test_unknown_height_and_nothing_to_show() {
            compare(board.pack([[500, 500]], 0, 10).columns, 1)
            compare(board.pack([[0], [0]], 100, 10).columns, 1)
        }
    }
}
