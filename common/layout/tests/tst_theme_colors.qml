import QtQuick
import QtTest
import "../../ThemeColors.js" as ThemeColors

TestCase {
    name: "ThemeColors"

    function test_named_colours_win() {
        var c = ThemeColors.resolve('accent = "#111111"\ngreen = "#222222"\ncolor2 = "#333333"\n')
        compare(c.accent, "#111111")
        compare(c.blue, "#111111")
        compare(c.green, "#222222")
    }

    function test_a_theme_with_only_terminal_colours() {
        var c = ThemeColors.resolve('color1 = "#aa0000"\ncolor2 = "#00aa00"\ncolor3 = "#aaaa00"\ncolor6 = "#00aaaa"\n')
        compare(c.red, "#aa0000")
        compare(c.green, "#00aa00")
        compare(c.yellow, "#aaaa00")
        compare(c.cyan, "#00aaaa")
    }

    function test_nothing_is_left_from_the_previous_theme() {
        ThemeColors.resolve('orange = "#ff8800"\nred = "#ff0000"\n')
        var c = ThemeColors.resolve('foreground = "#ffffff"\n')
        compare(c.orange, ThemeColors.DEFAULTS.orange)
        compare(c.red, ThemeColors.DEFAULTS.red)
    }
}
