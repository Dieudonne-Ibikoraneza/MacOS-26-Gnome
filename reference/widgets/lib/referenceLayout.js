// Coordinates measured from 01-desktop-widgets, relative to its 1920 × 1050 canvas.
// Each tuple is [horizontal center, vertical center, reference height].
export const slots = {
    'clock-analog': [314, 274, 200],
    'clock-analog-2': [546, 274, 200],
    'clock-analog-3': [778, 274, 200],
    'clock-digital': [1010, 274, 200],
    'clock-glass-text': [1306, 274, 200],
    'city-3': [1607, 274, 200],
    calendar: [460, 516, 220],
    music: [965, 516, 220],
    weather: [1465, 516, 220],
    'city-1': [307, 768, 220],
    timer: [680, 768, 220],
    'city-2': [1207, 768, 220],
    'city-digital': [1613, 768, 220],
};

export function fitSlot(prefix, area, size, useDefaultSize) {
    const [cx, cy, h] = slots[prefix];
    // Fit the card group rather than the invisible margins on ultrawide screens.
    const scale = Math.min(area.width / 1920, area.height / 940);
    const factor = useDefaultSize ? h * scale / size[1] : 1;
    const [width, height] = size.map(v => Math.max(1, Math.round(v * factor)));
    return {
        width, height,
        x: Math.round(area.x + area.width / 2 + (cx - 960) * scale - width / 2),
        y: Math.round(area.y + area.height / 2 + (cy - 525) * scale - height / 2),
    };
}
