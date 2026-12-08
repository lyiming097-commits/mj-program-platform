package com.maijie.expense;

import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.image.BufferedImage;
import java.nio.file.Path;
import javax.imageio.ImageIO;
import org.ofdrw.converter.canvas.CanvasImageMaker;
import org.ofdrw.core.basicType.ST_Box;
import org.ofdrw.reader.OFDReader;

/** Bounded, offline page renderer. Field extraction belongs to the image OCR. */
public final class OfdRenderer {
    public static void main(String[] args) {
        try (OFDReader reader = new OFDReader(args[0], false)) {
            int count = reader.getNumberOfPages();
            int maxPages = Integer.parseInt(args[2]);
            int maxDimension = Integer.parseInt(args[3]);
            if (count > maxPages) System.exit(3);
            if (count < 1) throw new IllegalArgumentException("Empty document");
            for (int i = 0; i < count; i++) {
                ST_Box size = reader.getPageInfo(i + 1).getSize();
                double longest = Math.max(size.getWidth(), size.getHeight());
                if (!Double.isFinite(longest) || size.getWidth() <= 0 || size.getHeight() <= 0) {
                    throw new IllegalArgumentException("Invalid page size");
                }
                // Same 180 dpi target and 3200px bound as PDF rendering.
                double ppm = Math.min(180.0 / 25.4, (maxDimension - 1) / longest);
                BufferedImage rendered = new CanvasImageMaker(reader, ppm).makePage(i);
                BufferedImage image = new BufferedImage(rendered.getWidth(), rendered.getHeight(), BufferedImage.TYPE_INT_RGB);
                Graphics2D graphics = image.createGraphics();
                graphics.setColor(Color.WHITE);
                graphics.fillRect(0, 0, image.getWidth(), image.getHeight());
                graphics.drawImage(rendered, 0, 0, null);
                graphics.dispose();
                ImageIO.write(image, "png", Path.of(args[1], String.format("page-%03d.png", i + 1)).toFile());
                image.flush();
                rendered.flush();
            }
        } catch (Exception e) {
            // Do not write invoice content or filesystem paths into server logs.
            System.exit(1);
        }
    }
}
