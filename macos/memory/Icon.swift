import AppKit

// Draw at each native size so that the pulse and the two small stars stay crisp.
func color(_ hex: Int) -> NSColor {
    NSColor(srgbRed: CGFloat(hex>>16)/255, green:CGFloat((hex>>8)&255)/255, blue:CGFloat(hex&255)/255, alpha:1)
}
func point(_ x:CGFloat,_ y:CGFloat) -> NSPoint { NSPoint(x:x,y:1024-y) }
func draw(_ pixels:Int, _ name:String) throws {
    let image = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:pixels,pixelsHigh:pixels,bitsPerSample:8,
        samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:image)
    let scale = CGFloat(pixels)/1024
    let transform = NSAffineTransform()
    transform.scale(by:scale)
    transform.concat()
    let tile = NSBezierPath(roundedRect:NSRect(x:98,y:98,width:828,height:828),xRadius:202,yRadius:202)
    NSGraphicsContext.saveGraphicsState()
    let shadow=NSShadow()
    shadow.shadowBlurRadius=20*scale
    shadow.shadowOffset=NSSize(width:0,height:-12*scale)
    shadow.shadowColor=NSColor.black.withAlphaComponent(0.36)
    shadow.set()
    color(0x171e39).setFill(); tile.fill()
    NSGraphicsContext.restoreGraphicsState()
    NSGradient(starting:color(0x344567),ending:color(0x121630))!.draw(in:tile,angle:-57)
    NSColor.white.withAlphaComponent(0.15).setStroke();tile.lineWidth=4;tile.stroke()
    let heart=NSBezierPath()
    heart.move(to:point(512,791))
    heart.curve(to:point(235,441),controlPoint1:point(443,738),controlPoint2:point(235,593))
    heart.curve(to:point(512,342),controlPoint1:point(235,278),controlPoint2:point(394,204))
    heart.curve(to:point(789,441),controlPoint1:point(630,204),controlPoint2:point(789,278))
    heart.curve(to:point(512,791),controlPoint1:point(789,593),controlPoint2:point(581,738))
    heart.close()
    NSGradient(colors:[color(0x66efce),color(0x79c6fc),color(0xc7a0ff)])!.draw(in:heart,angle:-36)
    let pulse=NSBezierPath()
    pulse.move(to:point(208,499))
    for p in [point(382,499),point(437,423),point(506,614),point(562,457),point(614,499),point(815,499)] {pulse.line(to:p)}
    pulse.lineWidth=40;pulse.lineCapStyle = .round;pulse.lineJoinStyle = .round
    color(0x1b2542).setStroke();pulse.stroke()
    func star(_ x:CGFloat,_ y:CGFloat,_ r:CGFloat){
        let path=NSBezierPath()
        path.move(to:point(x,y-r))
        for (dx,dy) in [(1,0),(0,1),(-1,0),(0,-1)] {
            path.curve(to:point(x+CGFloat(dx)*r,y+CGFloat(dy)*r),controlPoint1:point(x,y),controlPoint2:point(x,y))
        }
        path.fill()
    }
    color(0x171e39).setFill();star(761,283,117)
    color(0xd9fff8).setFill();star(761,283,95)
    if pixels>=48 {color(0x8bf0d0).setFill();star(673,203,37)}
    NSGraphicsContext.restoreGraphicsState()
    try image.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:name))
}
for size in [16,32,128,256,512] {
    for factor in [1,2] {
        try draw(size*factor,"\(CommandLine.arguments[1])/icon_\(size)x\(size)\(factor == 2 ? "@2x" : "").png")
    }
}
