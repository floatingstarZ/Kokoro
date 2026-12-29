import AppKit

let size = 1024.0
let image = NSImage(size: NSSize(width: size, height: size))
image.lockFocus()
func color(_ rgb: Int) -> NSColor {
  NSColor(
    srgbRed: CGFloat((rgb >> 16) & 255) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
    blue: CGFloat(rgb & 255) / 255, alpha: 1)
}
let tile = NSBezierPath(
  roundedRect: NSRect(x: 62, y: 62, width: 900, height: 900), xRadius: 208, yRadius: 208)
NSGraphicsContext.saveGraphicsState()
let shadow = NSShadow()
shadow.shadowColor = NSColor.black.withAlphaComponent(0.28)
shadow.shadowBlurRadius = 26
shadow.shadowOffset = NSSize(width: 0, height: -14)
shadow.set()
color(0x18233c).setFill()
tile.fill()
NSGraphicsContext.restoreGraphicsState()
NSGradient(colors: [color(0x344064), color(0x191d39), color(0x10152b)])!.draw(in: tile, angle: -65)
NSColor.white.withAlphaComponent(0.17).setStroke()
tile.lineWidth = 3
tile.stroke()
let heart = NSBezierPath()
heart.move(to: NSPoint(x: 512, y: 238))
heart.curve(
  to: NSPoint(x: 217, y: 605), controlPoint1: NSPoint(x: 384, y: 343),
  controlPoint2: NSPoint(x: 217, y: 454))
heart.curve(
  to: NSPoint(x: 512, y: 706), controlPoint1: NSPoint(x: 217, y: 780),
  controlPoint2: NSPoint(x: 404, y: 858))
heart.curve(
  to: NSPoint(x: 807, y: 605), controlPoint1: NSPoint(x: 620, y: 858),
  controlPoint2: NSPoint(x: 807, y: 780))
heart.curve(
  to: NSPoint(x: 512, y: 238), controlPoint1: NSPoint(x: 807, y: 454),
  controlPoint2: NSPoint(x: 640, y: 343))
heart.close()
NSGradient(colors: [color(0x72ebd0), color(0x75ccfa), color(0xb1a0ff)])!.draw(in: heart, angle: -38)
let pulse = NSBezierPath()
pulse.move(to: NSPoint(x: 186, y: 558))
for (x, y) in [(374, 558), (436, 644), (514, 432), (590, 594), (621, 558), (832, 558)] {
  pulse.line(to: NSPoint(x: x, y: y))
}
pulse.lineWidth = 46
pulse.lineCapStyle = .round
pulse.lineJoinStyle = .round
color(0x1c2341).setStroke()
pulse.stroke()
image.unlockFocus()
let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "icon.png"))
