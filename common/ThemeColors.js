.pragma library

// The palette from a theme's colors.toml. Every colour is always set: a theme that names none falls back to the
// terminal colours (color1 is red, and so on) and then to the defaults, never to what the previous theme had.
var DEFAULTS = {
    background: "#181d20", foreground: "#d3c6aa", accent: "#7fbbb3", cyan: "#83c092",
    green: "#a7c080", yellow: "#dbbc7f", orange: "#e69875", red: "#e67e80"
}

function resolve(raw) {
    var map = {}
    var lines = raw.split(/\r?\n/)
    for (var i = 0; i < lines.length; i++) {
        var m = lines[i].match(/^\s*([a-zA-Z0-9_]+)\s*=\s*"([^"]+)"/)
        if (m) map[m[1]] = m[2]
    }
    var accent = map.accent || map.blue || map.color4 || DEFAULTS.accent
    return {
        background: map.darker_background || map.background || DEFAULTS.background,
        foreground: map.foreground || DEFAULTS.foreground,
        accent: accent,
        blue: map.bright_blue || map.blue || accent,
        cyan: map.cyan || map.color6 || map.accent || DEFAULTS.cyan,
        green: map.green || map.color2 || DEFAULTS.green,
        yellow: map.yellow || map.color3 || DEFAULTS.yellow,
        orange: map.orange || DEFAULTS.orange,
        red: map.red || map.color1 || DEFAULTS.red
    }
}
