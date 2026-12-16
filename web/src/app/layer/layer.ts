import {Component, Input, OnInit} from '@angular/core';
import {Palette as WrfCloudPalette, WrfLayerGroup} from "../client-api";
import {WrfViewerComponent} from "../wrf-viewer/wrf-viewer";
import {contourLevelCount, legendMax, legendTicks, LegendTick} from "./legend-gradient";
import {Palette} from '@ncar/colors';


@Component({
    selector: 'app-layer',
    templateUrl: './layer.html',
    styleUrls: ['./layer.sass'],
    standalone: false
})
export class LayerComponent implements OnInit
{
  @Input() layerGroup: WrfLayerGroup|undefined;

  /**
   * 'controls' shows the visibility checkbox and opacity slider (side panel),
   * 'legend' shows only the color legend (under the map)
   */
  @Input() mode: 'controls'|'legend' = 'controls';


  /**
   * Viewer singleton to manipulate layers on the map
   */
  private viewer: WrfViewerComponent;

  /**
   * Palette that the cached legend ticks were made for
   */
  private ticksPalette: any = undefined;


  /**
   * Cached legend ticks
   */
  private ticksCache: LegendTick[] = [];


  constructor()
  {
    this.viewer = WrfViewerComponent.singleton;
  }


  ngOnInit(): void
  {
  }


  /**
   * Get the CSS background for the color legend: one solid band between each pair of neighboring contour levels, matching the
   * polygons drawn on the map (the under and over regions are not part of the bar). The palette is interpolated to the number
   * of regions the layer was drawn with, not the palette's default number of colors.
   *
   * @returns A CSS background-image value, or null if there is no layer group
   */
  public legendBackground(): string|null
  {
    /* nothing to draw without a layer group */
    if (this.layerGroup == undefined)
      return null;

    const layerPalette: WrfCloudPalette = this.layerGroup.palette;
    let palette: Palette = new Palette(layerPalette.palette_name);

    /* number of contour levels on the map: an explicit list, or evenly spaced levels from the range and interval */
    const levelCount: number = layerPalette.levels ? layerPalette.levels.length :
      (layerPalette.contour_interval ?
        contourLevelCount(layerPalette.min_value, layerPalette.max_value, layerPalette.contour_interval) : 0);

    /* without levels the bar is a smooth gradient of the palette */
    if (levelCount === 0)
      return palette.getLinearGradient();

    /* one color per map region (levels + 1), then drop the under and over regions, which are not part of the bar */
    const regions: number[][] = palette.interpolate(levelCount + 1).colorValues!;
    palette = new Palette();
    palette.colorValues = regions.length > 2 ? regions.slice(1, -1) : regions;
    return palette.getLinearGradient();
  }


  /**
   * Get the value to label the high end of the color legend with
   */
  public legendMaxValue(): number|undefined
  {
    return this.layerGroup ? legendMax(this.layerGroup.palette) : undefined;
  }


  /**
   * Get the labeled ticks for the color legend, or an empty list to label only the min and max.  The list is cached for each palette
   * so the template does not get a new list on every change detection pass.
   */
  public legendTickList(): LegendTick[]
  {
    const palette = this.layerGroup?.palette;
    if (palette === undefined)
      return [];
    if (palette !== this.ticksPalette)
    {
      this.ticksPalette = palette;
      this.ticksCache = legendTicks(palette);
    }
    return this.ticksCache;
  }


  public percentLabel(value: number): string
  {
    return Math.round(value * 100) + '%';
  }
}
