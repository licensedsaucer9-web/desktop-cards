import QtQuick

// Places the cards in columns that grow from the bottom right corner, moving whatever does not fit in this item's
// height to the next column on the left. `groups` holds one list of cards per preferred column, rightmost first,
// each listed top to bottom. A card that overflows goes on top of the next group's cards (those keep their place at
// the bottom), and further columns are added as needed. Hidden cards take no room.
// The cards must be children of this item; their x, y and width are set here, their height is their own.
Item {
    id: board

    property var groups: []
    property int columnWidth: 0
    property int gap: 0

    // Reads every card's visibility and height, so it is recomputed whenever one of them changes.
    readonly property var placement: pack(groups.map(cards => cards.map(card => card.visible ? card.implicitHeight : 0)),
                                          height, gap)
    readonly property int columns: placement.columns
    readonly property int usedWidth: columns * columnWidth + (columns - 1) * gap

    onPlacementChanged: apply()
    onWidthChanged: apply()
    onColumnWidthChanged: apply()

    // heights: per group, top to bottom; 0 means hidden. available <= 0 means the height is not known yet, so
    // nothing overflows. Returns the number of columns and, in the shape of `heights`, each card's column (0 is the
    // rightmost) and the distance from the bottom edge to the card's bottom (null for a hidden card).
    function pack(heights, available, gap) {
        const spots = heights.map(group => group.map(() => null))
        let carried = []
        let columns = 0
        for (let column = 0; column < heights.length || carried.length > 0; column++) {
            // Bottom to top: the column's own cards first, then what overflowed from the column to the right.
            const own = column < heights.length
                ? heights[column].map((h, i) => ({ group: column, index: i, height: h })).reverse() : []
            const queue = own.concat(carried).filter(card => card.height > 0)
            let used = 0
            let placed = 0
            for (const card of queue) {
                const bottom = placed > 0 ? used + gap : 0
                // A card taller than the whole column still gets one to itself.
                if (placed > 0 && available > 0 && bottom + card.height > available) break
                spots[card.group][card.index] = { column: column, bottom: bottom }
                used = bottom + card.height
                placed++
                columns = column + 1
            }
            carried = queue.slice(placed)
        }
        return { columns: Math.max(1, columns), spots: spots }
    }

    function apply() {
        groups.forEach((cards, g) => cards.forEach((card, i) => {
            card.width = columnWidth
            const spot = placement.spots[g] ? placement.spots[g][i] : null
            if (!spot) return
            card.x = width - columnWidth - spot.column * (columnWidth + gap)
            card.y = height - spot.bottom - card.implicitHeight
        }))
    }
}
