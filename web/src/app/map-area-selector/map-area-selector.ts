import {AfterViewInit, Component, EventEmitter, Input, OnChanges, OnDestroy, Output, SimpleChanges} from '@angular/core';
import {Map, View} from 'ol';
import {Layer} from 'ol/layer';
import TileLayer from 'ol/layer/Tile';
import {OSM} from 'ol/source';
import {useGeographic} from 'ol/proj';
import {platformModifierKeyOnly} from "ol/events/condition";
import {DragBox} from "ol/interaction";
import {DragBoxEvent} from "ol/interaction/DragBox";
import VectorLayer from "ol/layer/Vector";
import VectorSource from "ol/source/Vector";
import {Fill, Stroke, Style} from "ol/style";
import Feature from "ol/Feature.js";
import {Polygon} from "ol/geom";
import {NestedDomain} from "../client-api";


/**
 * The box the user draws: the innermost domain.  Longitudes are east of Greenwich (-180 to 180).  A box whose west
 * edge is greater than its east edge crosses the International Date Line, e.g. west 176 and east -178 is 6 degrees wide.
 */
export interface DomainBox
{
  south: number;
  north: number;
  west: number;
  east: number;
}


/**
 * Lets the user draw (or type in) the box for the innermost domain.  The outer domains are not shown unless something
 * is wrong: the parent passes in the offending ones and the box is drawn red.
 */
@Component({
    selector: 'app-map-area-selector',
    templateUrl: './map-area-selector.html',
    styleUrls: ['./map-area-selector.sass'],
    standalone: false
})
export class MapAreaSelectorComponent implements AfterViewInit, OnChanges, OnDestroy
{
  /** The current box, or undefined before the user has drawn one */
  @Input() box: DomainBox|undefined;

  /** True when the box breaks a limit: it is drawn red */
  @Input() invalid: boolean = false;

  /** Outer domains to draw (only the ones that caused a problem) */
  @Input() outerDomains: Array<NestedDomain> = [];

  /** The user drew or typed a new box */
  @Output() boxChange = new EventEmitter<DomainBox>();

  private map: Map | undefined;

  /** Resizes the map when its container is shown or resized, and the number of times we waited for the container */
  private resizeObserver: ResizeObserver|undefined;
  private initTries: number = 0;

  /** True once the map has been zoomed to the box (it cannot be zoomed while it has no size) */
  private fitted: boolean = false;


  /** Values in the number inputs */
  public north: number|null = null;
  public south: number|null = null;
  public east: number|null = null;
  public west: number|null = null;


  /** Message under the inputs when the typed values cannot be used */
  public inputMessage: string = '';


  /** Corner clicked when the user started dragging a box */
  private boxStartCoords: Array<number>|undefined;


  /** Layers holding the box and the outer domains */
  private domainLayer: VectorLayer<any>|undefined;
  private outerLayer: VectorLayer<any>|undefined;


  /**
   * Initialize the map once the page is loaded
   */
  public ngAfterViewInit(): void
  {
    this.fromInput();
    setTimeout(this.initMap.bind(this), 250);
  }


  /**
   * The parent changed the box, the problem state or the outer domains: redraw
   */
  public ngOnChanges(changes: SimpleChanges): void
  {
    if (changes['box'] !== undefined && !changes['box'].firstChange)
      this.fromInput();
    this.draw();
  }


  /**
   * Copy the box from the parent into the number inputs
   */
  private fromInput(): void
  {
    this.south = this.box?.south ?? null;
    this.north = this.box?.north ?? null;
    this.west = this.box?.west ?? null;
    this.east = this.box?.east ?? null;
  }


  /**
   * Initialize the map
   */
  private initMap(): void
  {
    /* use longitude/latitude for all coordinates */
    useGeographic();

    /* empty the map element */
    const element: HTMLElement|null = document.getElementById('area-map');
    if (element === null)
    {
      /* the tab or step holding the map is not on the page yet: try again shortly */
      if (this.initTries++ < 20)
        setTimeout(this.initMap.bind(this), 250);
      return;
    }
    element.innerHTML = '';

    /* set up the map */
    const view: View = new View({projection: 'EPSG:3857', center: [0, 20], zoom: 2});
    const osmLayer: Layer = new TileLayer({source: new OSM()});
    this.outerLayer = new VectorLayer({source: new VectorSource({}), style: () => MapAreaSelectorComponent.outerStyle()});
    this.domainLayer = new VectorLayer({source: new VectorSource({}), style: () => this.boxStyle()});
    this.map = new Map({target: 'area-map', layers: [osmLayer, this.outerLayer, this.domainLayer], view: view});

    /* allow the user to draw a box: hold Ctrl (Cmd on a Mac) and drag */
    const dragBox: DragBox = new DragBox({condition: platformModifierKeyOnly});
    dragBox.on('boxstart', this.doBoxStart.bind(this));
    dragBox.on('boxend', this.doBoxEnd.bind(this));
    this.map.addInteraction(dragBox);

    /* the map is often created while its tab or step is hidden (zero size): resize it whenever it is shown or resized */
    this.resizeObserver?.disconnect();
    this.resizeObserver = new ResizeObserver(() => {
      this.map?.updateSize();
      if (!this.fitted && this.box !== undefined && element.clientWidth > 0)
      {
        this.fitted = true;
        this.zoomTo(this.box);
      }
    });
    this.resizeObserver.observe(element);

    /* draw a box if we have one, and show it */
    this.draw();
    if (this.box !== undefined && element.clientWidth > 0)
    {
      this.fitted = true;
      this.zoomTo(this.box);
    }
  }


  /**
   * Stop watching the map's size
   */
  public ngOnDestroy(): void
  {
    this.resizeObserver?.disconnect();
    this.map?.setTarget(undefined);
  }


  /**
   * Style of the user's box: grey, or red when it breaks a limit
   */
  private boxStyle(): Style
  {
    return new Style({
      stroke: new Stroke({color: this.invalid ? '#d32f2f' : '#444444', width: 3}),
      fill: new Fill({color: this.invalid ? '#d32f2f33' : '#cccccc44'}),
    });
  }


  /**
   * Style of an outer domain that caused a problem: dashed red outline
   */
  private static outerStyle(): Style
  {
    return new Style({stroke: new Stroke({color: '#d32f2f', width: 2, lineDash: [8, 6]})});
  }


  /**
   * The user pressed the mouse button to start a box
   */
  private doBoxStart(event: any): void
  {
    if (event instanceof DragBoxEvent)
      this.boxStartCoords = event.coordinate;
  }


  /**
   * The user finished a box: save the corners and tell the parent
   */
  private doBoxEnd(event: any): void
  {
    if (!(event instanceof DragBoxEvent) || this.boxStartCoords === undefined)
      return;

    const start: Array<number> = this.boxStartCoords;
    const end: Array<number> = event.coordinate;
    this.north = MapAreaSelectorComponent.round(Math.max(start[1], end[1]));
    this.south = MapAreaSelectorComponent.round(Math.min(start[1], end[1]));
    this.east = MapAreaSelectorComponent.wrap(Math.max(start[0], end[0]));
    this.west = MapAreaSelectorComponent.wrap(Math.min(start[0], end[0]));
    this.valuesChanged();
  }


  /**
   * The user typed a boundary, or a drag finished: check the values and tell the parent
   */
  public valuesChanged(): void
  {
    this.inputMessage = '';
    if (this.north === null || this.south === null || this.east === null || this.west === null)
      return;

    if (this.north <= this.south)
      this.inputMessage = 'The north boundary must be north of the south boundary.';
    else if (this.east === this.west)
      this.inputMessage = 'The east and west boundaries must be different.';
    else if (Math.abs(this.north) > 90 || Math.abs(this.south) > 90 || Math.abs(this.east) > 180 || Math.abs(this.west) > 180)
      this.inputMessage = 'Latitudes must be from -90 to 90 and longitudes from -180 to 180.';
    if (this.inputMessage !== '')
      return;

    this.box = {south: this.south, north: this.north, west: this.west, east: this.east};
    this.draw();
    this.boxChange.emit(this.box);
  }


  /**
   * Draw the box, and any outer domains that caused a problem
   */
  private draw(): void
  {
    if (this.map === undefined || this.domainLayer === undefined || this.outerLayer === undefined)
      return;

    const boxSource: VectorSource = new VectorSource({});
    if (this.box !== undefined)
      boxSource.addFeature(MapAreaSelectorComponent.polygon(this.box));
    this.domainLayer.setSource(boxSource);

    const outerSource: VectorSource = new VectorSource({});
    for (const domain of this.outerDomains)
      outerSource.addFeature(MapAreaSelectorComponent.polygon(domain));
    this.outerLayer.setSource(outerSource);

    this.map.render();
  }


  /**
   * Fit the map to a box, with a margin
   */
  private zoomTo(box: DomainBox): void
  {
    const east: number = MapAreaSelectorComponent.eastOf(box);
    const dx: number = (east - box.west) * 0.5;
    const dy: number = (box.north - box.south) * 0.5;
    this.map?.getView().fit([box.west - dx, box.south - dy, east + dx, box.north + dy], {duration: 0});
  }


  /**
   * The east edge as a longitude greater than the west edge.  For a box that crosses the International Date Line the
   * east edge is past 180 (the map repeats the world there), e.g. west 176 and east -178 gives 182.
   */
  private static eastOf(box: DomainBox): number
  {
    return box.east < box.west ? box.east + 360 : box.east;
  }


  /**
   * Build a map feature for a box
   */
  private static polygon(box: DomainBox): Feature
  {
    const east: number = MapAreaSelectorComponent.eastOf(box);
    return new Feature(new Polygon([[
      [box.west, box.north], [east, box.north], [east, box.south], [box.west, box.south], [box.west, box.north]
    ]]));
  }


  /**
   * Round to 4 decimal places, which is on the order of a few meters
   */
  private static round(value: number): number
  {
    return Number.parseFloat(value.toFixed(4));
  }


  /**
   * Keep a longitude between -180 and 180
   */
  private static wrap(longitude: number): number
  {
    while (longitude > 180) longitude -= 360;
    while (longitude < -180) longitude += 360;
    return MapAreaSelectorComponent.round(longitude);
  }
}
