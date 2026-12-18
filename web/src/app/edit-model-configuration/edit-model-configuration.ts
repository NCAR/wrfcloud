import {Component, Inject, OnDestroy, OnInit} from '@angular/core';
import {
  AddModelConfigurationRequest, AddModelConfigurationResponse,
  DeleteModelConfigurationRequest, DeleteModelConfigurationResponse,
  ModelConfiguration, NestedDomain, PreviewModelConfigurationRequest, PreviewModelConfigurationResponse,
  UpdateModelConfigurationRequest, UpdateUserResponse
} from "../client-api";
import {MAT_DIALOG_DATA, MatDialogRef} from "@angular/material/dialog";
import {AppComponent} from "../app";
import {DomainBox} from "../map-area-selector/map-area-selector";
import {
  DATA_SOURCES, DataSourceOption, DEFAULT_BASIC, getDataSource, nearestResolution, PHYSICS_SUITES, PROJECTIONS
} from "./basic-options";

@Component({
    selector: 'app-edit-model-configuration',
    templateUrl: './edit-model-configuration.html',
    styleUrls: ['./edit-model-configuration.sass'],
    standalone: false
})
export class EditModelConfigurationComponent implements OnInit, OnDestroy
{
  /**
   * Options for the basic-mode dropdowns
   */
  public dataSources = DATA_SOURCES;
  public projections = PROJECTIONS;
  public physicsSuites = PHYSICS_SUITES;


  /**
   * Busy flag
   */
  public busy: boolean = false;


  /**
   * Application singleton
   */
  public app: AppComponent;


  /**
   * Configuration to edit
   */
  public modelConfig: ModelConfiguration;


  /**
   * Which tab is showing: 0 = Basic (settings, then the map), 1 = Advanced (upload namelists).  The two are separate:
   * a configuration is one or the other, and nothing is carried over when the user switches.
   */
  public tabIndex: number = 0;


  /**
   * The choices in basic mode
   */
  public inputModel: string = DEFAULT_BASIC.input_model;
  public resolution: number = DEFAULT_BASIC.resolution;
  public projection: string = DEFAULT_BASIC.projection;
  public physicsSuite: string = DEFAULT_BASIC.physics_suite;


  /**
   * The box the user drew for the innermost domain
   */
  public box: DomainBox|undefined;


  /**
   * Result of the last preview: problems with the box, the outer domains to draw (problem cases only), and the namelists
   */
  public problems: Array<string> = [];
  public outerDomains: Array<NestedDomain> = [];
  public wpsNamelist: string|undefined;
  public wrfNamelist: string|undefined;
  public previewCores: number|undefined;
  public previewing: boolean = false;
  private previewTimer: any;
  private previewSequence: number = 0;


  /**
   * Option to automatically decide the core count
   */
  public autoCoreCount: boolean = false;


  /**
   * A flag to tell us if we are editing an existing configuration or creating a new one
   */
  public edit: boolean;


  /**
   * A flag to tell us if we are editing an existing configuration or creating a new one
   */
  public create: boolean;


  /**
   * Show a hint for the configuration name
   */
  public showNameHint: boolean = false;


  /**
   * Copy data into the configuration object
   *
   * @param dialogRef
   * @param data
   */
  constructor(public dialogRef: MatDialogRef<EditModelConfigurationComponent>, @Inject(MAT_DIALOG_DATA) public data: {modelConfig: ModelConfiguration, edit: boolean})
  {
    /* get singleton */
    this.app = AppComponent.singleton;

    /* deep copy */
    this.modelConfig = JSON.parse(JSON.stringify(data.modelConfig));
    this.autoCoreCount = this.modelConfig.cores === 0;

    /* set the edit/create flag */
    this.edit = data.edit;
    this.create = !this.edit;

    /* a new configuration starts in basic mode.  Saved configurations without a mode were made from namelists. */
    if (this.edit && this.modelConfig.mode !== 'basic')
      this.tabIndex = 1;
    if (this.modelConfig.mode === 'basic' && this.modelConfig.basic !== undefined)
    {
      const basic = this.modelConfig.basic;
      this.inputModel = basic.input_model;
      this.resolution = nearestResolution(getDataSource(basic.input_model), basic.resolution);
      this.projection = basic.projection;
      this.physicsSuite = basic.physics_suite;
      this.box = basic.domain;
    }
  }


  /**
   * Check the box that was loaded
   */
  ngOnInit(): void
  {
    if (this.box !== undefined)
      this.preview();
  }


  /**
   * Stop any pending preview
   */
  ngOnDestroy(): void
  {
    clearTimeout(this.previewTimer);
  }


  /**
   * Get the selected data source
   */
  public get dataSource(): DataSourceOption
  {
    return getDataSource(this.inputModel);
  }


  /**
   * The input data changed, so the resolution choices changed: pick the finest one
   */
  public inputModelChanged(): void
  {
    const resolutions = this.dataSource.resolutions;
    this.resolution = resolutions[resolutions.length - 1].meters;
    this.settingsChanged();
  }


  /**
   * One of the settings changed: check the domain again
   */
  public settingsChanged(): void
  {
    this.preview();
  }


  /**
   * The user drew or typed a box
   */
  public boxChanged(box: DomainBox): void
  {
    this.box = box;
    this.preview();
  }


  /**
   * Ask the server to build the domains for the current choices, without saving.  The server owns the rules (size
   * limits, outer domains), so the problems shown here are the ones that would stop the configuration being saved.
   */
  public preview(): void
  {
    clearTimeout(this.previewTimer);
    if (this.box === undefined)
      return;

    this.previewing = true;
    const sequence: number = ++this.previewSequence;
    this.previewTimer = setTimeout(() => {
      const requestData: PreviewModelConfigurationRequest = {
        model_config: {...this.modelConfig, mode: 'basic', basic: this.basicSettings(), wps_namelist: '', wrf_namelist: ''}
      };
      this.app.api.sendPreviewModelConfiguration(requestData, (response: PreviewModelConfigurationResponse) => {
        /* ignore a response to a request that is out of date */
        if (sequence !== this.previewSequence)
          return;
        this.handlePreviewResponse(response);
      });
    }, 300);
  }


  /**
   * Show the result of a preview.  Outer domains are drawn only when one of them is the problem.
   */
  private handlePreviewResponse(response: PreviewModelConfigurationResponse): void
  {
    this.previewing = false;
    if (!response.ok)
    {
      this.problems = response.errors ?? ['The domain could not be checked.'];
      this.outerDomains = [];
      this.wpsNamelist = undefined;
      this.wrfNamelist = undefined;
      return;
    }

    const data = response.data;
    this.problems = data.problems.map(problem => problem.message);
    const innermost: number = data.domains.length;
    const problemDomains: Array<number> = data.problems
      .map(problem => problem.domain_id)
      .filter((id): id is number => id !== null && id !== innermost);
    this.outerDomains = data.domains.filter(domain => problemDomains.indexOf(domain.domain_id) >= 0);
    this.wpsNamelist = data.wps_namelist;
    this.wrfNamelist = data.wrf_namelist;
    this.previewCores = data.cores;
  }


  /**
   * The choices to send to the server
   */
  private basicSettings(): any
  {
    return {
      input_model: this.inputModel,
      resolution: this.resolution,
      projection: this.projection,
      physics_suite: this.physicsSuite,
      domain: this.box,
    };
  }


  /**
   * Can the basic configuration be saved?  The box must exist and the server must have found no problems.
   */
  public get basicReady(): boolean
  {
    return this.box !== undefined && this.problems.length === 0 && !this.previewing && this.wrfNamelist !== undefined;
  }


  /**
   * Can the configuration be saved?
   */
  public get canSave(): boolean
  {
    const nameOk: boolean = !!this.modelConfig.name && !this.showNameHint;
    const contentOk: boolean = this.tabIndex === 0 ? this.basicReady : (!!this.modelConfig.wps_namelist && !!this.modelConfig.wrf_namelist);
    return nameOk && contentOk && !this.busy;
  }


  /**
   * Why the configuration cannot be saved yet, in words
   */
  public get saveHint(): string
  {
    if (!this.modelConfig.name)
      return 'Enter a name for the configuration.';
    if (this.showNameHint)
      return 'The name can only have letters, numbers, dashes and underscores.';
    if (this.tabIndex === 0)
      return this.box === undefined ? 'Draw the domain on the map (next step).' : '';
    return !this.modelConfig.wps_namelist || !this.modelConfig.wrf_namelist ? 'Load or paste both namelists.' : '';
  }


  /**
   * Download the namelists built for the current choices, so they can be kept and uploaded later as an advanced
   * configuration
   */
  public downloadNamelists(): void
  {
    if (this.wpsNamelist === undefined || this.wrfNamelist === undefined)
      return;
    EditModelConfigurationComponent.download('namelist.wps', this.wpsNamelist);
    EditModelConfigurationComponent.download('namelist.input', this.wrfNamelist);
  }


  /**
   * Save text as a file on the user's computer
   */
  private static download(fileName: string, text: string): void
  {
    const url: string = URL.createObjectURL(new Blob([text], {type: 'text/plain'}));
    const link: HTMLAnchorElement = document.createElement('a');
    link.href = url;
    link.download = fileName;
    link.click();
    URL.revokeObjectURL(url);
  }


  /**
   * Set the fields that depend on the mode before sending the configuration to the server
   */
  private prepareForSave(): void
  {
    /* domain center and size should be computed on the server-side */
    delete this.modelConfig['domain_center'];
    delete this.modelConfig['domain_size'];

    if (this.tabIndex === 0)
    {
      /* the server builds the namelists from the basic settings */
      this.modelConfig.mode = 'basic';
      this.modelConfig.basic = this.basicSettings();
      this.modelConfig.wps_namelist = '';
      this.modelConfig.wrf_namelist = '';
    }
    else
    {
      this.modelConfig.mode = 'advanced';
      delete this.modelConfig['basic'];
    }
    if (this.autoCoreCount)
      this.modelConfig.cores = 0;
  }


  /**
   * Submit the updates to the server
   */
  public updateModelConfiguration(): void
  {
    /* start the spinner */
    this.busy = true;
    this.prepareForSave();

    /* send the update request to the API */
    const requestData: UpdateModelConfigurationRequest = {
      model_config: this.modelConfig
    };
    this.app.api.sendUpdateModelConfiguration(requestData, this.handleUpdateModelConfigurationResponse.bind(this));
  }


  /**
   * Duplicate the configuration
   */
  public duplicateModelConfiguration(): void
  {
    this.create = true;
    this.edit = false;
    this.modelConfig.name = this.modelConfig.name + '_copy';
  }


  /**
   * Handle a response
   *
   * @param response
   */
  public handleUpdateModelConfigurationResponse(response: UpdateUserResponse): void
  {
    this.busy = false;

    if (response.ok)
      this.dialogRef.close();
    else
      this.app.showErrorDialog(response.errors);
  }


  /**
   * Delete a configuration from the system
   */
  public deleteModelConfiguration(): void
  {
    /* start the spinner */
    this.busy = true;

    /* send an API request to delete the configuration */
    const requestData: DeleteModelConfigurationRequest = {
      configuration_name: this.modelConfig.name
    };
    this.app.api.sendDeleteModelConfiguration(requestData, this.handleDeleteModelConfigurationResponse.bind(this));
  }


  /**
   * Handle a response
   *
   * @param response
   */
  public handleDeleteModelConfigurationResponse(response: DeleteModelConfigurationResponse): void
  {
    this.busy = false;

    if (response.ok)
      this.dialogRef.close();
    else
      this.app.showErrorDialog(response.errors);
  }


  /**
   * Create a new configuration in the system
   */
  public createModelConfiguration(): void
  {
    /* start the spinner */
    this.busy = true;
    this.prepareForSave();

    /* send an API request to add the configuration */
    const requestData: AddModelConfigurationRequest = {model_config: this.modelConfig};
    this.app.api.sendAddModelConfiguration(requestData, this.handleCreateModelConfigurationResponse.bind(this));
  }


  /**
   * Handle a response
   *
   * @param response
   */
  public handleCreateModelConfigurationResponse(response: AddModelConfigurationResponse): void
  {
    /* stop the spinner */
    this.busy = false;

    /* handle the response */
    if (response.ok)
      this.dialogRef.close();
    else
      this.app.showErrorDialog(response.errors);
  }


  /**
   * Load a namelist file from local disk
   * @param type
   */
  public loadNamelistFile(type: 'wrf'|'wps'): void
  {
    /* trigger the hidden file input element */
    const fileInput = document.getElementById(type + '-namelist-file');
    if (fileInput !== undefined && fileInput !== null)
      fileInput.click();
  }


  /**
   *
   * @param event
   * @param type Either WPS or WRF
   */
  public fileSelected(event: any, type: 'wrf'|'wps'): void
  {
    /* get the file name */
    const file = event.target.files[0];

    /* create a new reader and set up the load listener */
    const fileReader = new FileReader();
    const loadHandler = type === 'wrf' ?
      this.wrfNamelistLoaded.bind(this) :
      this.wpsNamelistLoaded.bind(this);
    fileReader.addEventListener('load', loadHandler);

    /* read the file -- call handler when ready */
    fileReader.readAsText(file);
  }


  /**
   * Validate the configuration name as the user types
   */
  public validateConfigName(): void
  {
    /* alphanumeric, dashes, and underscores only */
    const matches: Array<String>|null = this.modelConfig.name.match(/^[a-zA-Z0-9_-]+/)
    if (matches && matches.length > 0)
      if (matches[0].length === this.modelConfig.name.length)
      {
        this.showNameHint = false;
        return;
      }
    this.showNameHint = true;
  }


  /**
   * Final step to load a file from local disk
   *
   * @param event Contains the file contents
   * @private
   */
  private wpsNamelistLoaded(event: any): void
  {
    /* set as the WPS text */
    this.modelConfig.wps_namelist = event.target.result;
  }


  /**
   * Final step to load a file from local disk
   *
   * @param event Contains the file contents
   * @private
   */
  private wrfNamelistLoaded(event: any): void
  {
    /* set as the WRF text */
    this.modelConfig.wrf_namelist = event.target.result;
  }
}
