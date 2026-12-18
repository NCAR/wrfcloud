from dataclasses import asdict
from typing import Tuple, Union

import yaml

from wrfcloud.api.actions import Action
from wrfcloud.config.domains import DomainPlan
from wrfcloud.config import WrfConfig
from wrfcloud.config import add_config_to_system
from wrfcloud.config import get_config_from_system
from wrfcloud.config import get_all_configs_in_system
from wrfcloud.config import delete_config_from_system
from wrfcloud.config import update_config_in_system


def build_basic_configuration(action: Action, config: WrfConfig) -> Tuple[bool, Union[DomainPlan, None]]:
    """
    In basic mode, build the namelists from the user's choices.  Problems with the choices are added to the action's
    errors so they reach the user.
    :param action: The action running the request
    :param config: The configuration, which gets its namelists set when it is in basic mode
    :return: True if the configuration can be used, and the domain plan (basic mode only)
    """
    plan, messages = config.build_basic()
    action.errors.extend(messages)
    return len(messages) == 0, plan


class AddModelConfiguration(Action):
    """
    Add a new model configuration to the system
    """
    def validate_request(self) -> bool:
        """
        Validate the request object
        :return: True if the request is valid, otherwise False
        """
        # expected parameters
        required = ['model_config']
        optional = []

        # validate the request
        return self.check_request_fields(required, optional)

    def perform_action(self) -> bool:
        """
        Add a new model configuration to the system
        :return: True if the action ran successfully
        """
        try:
            # build a WrfConfig object
            config: WrfConfig = WrfConfig(self.request['model_config'])

            # in basic mode, the namelists are built here from the user's choices
            ok, _ = build_basic_configuration(self, config)
            if not ok:
                return False

            # validate the configuration data
            if not config.validate():
                self.errors.append('Configuration is invalid.')
                self.log.error('Invalid configuration data: ' + yaml.safe_dump(config.data, indent=2))
                return False

            # check if there is already a configuration with the same name
            existing: WrfConfig = get_config_from_system(config.name)
            if existing is not None:
                self.errors.append('The configuration name is already in use. Please choose a unique name.')
                self.log.error(f'The name {config.name} is already in use.')
                return False

            # add the model configuration to the system
            ok = add_config_to_system(config)
            if ok:
                self.response['model_config'] = config.sanitized_data
            return ok
        except Exception as e:
            self.log.error('Failed to add a model configuration to the system', e)
            self.errors.append('General error')
            return False


class ListModelConfigurations(Action):
    """
    Get a list of all the model configurations in the system
    """
    def validate_request(self) -> bool:
        """
        Validate the request object
        :return: True if the request is valid, otherwise False
        """
        # no required parameters
        required = []

        # optional parameters
        optional = ['configuration_name']

        # validate the request
        return self.check_request_fields(required, optional)

    def perform_action(self) -> bool:
        """
        Put a list of all model configurations in the response object
        :return: True if the action ran successfully
        """
        try:
            # get the configuration(s) from the system
            configs = get_all_configs_in_system() if 'configuration_name' not in self.request \
                else [get_config_from_system(self.request['configuration_name'])]

            # check for the configuration name not found case
            if 'configuration_name' in self.request and None in configs:
                self.errors.append(f'Configuration name not found.')
                self.log.error('Configuration name not found: ' + self.request['configuration_name'])
                return False

            # put the sanitized user data into the response
            self.response['model_configs'] = [config.sanitized_data for config in configs]
        except Exception as e:
            self.log.error('Failed to get a list of model configurations in the system', e)
            self.errors.append('General error')
            return False

        return True


class DeleteModelConfiguration(Action):
    """
    Delete a model configuration from the system
    """
    def validate_request(self) -> bool:
        """
        Validate the request object
        :return: True if the request is valid, otherwise False
        """
        # expected parameters
        required = ['configuration_name']
        optional = []

        # validate the request
        return self.check_request_fields(required, optional)

    def perform_action(self) -> bool:
        """
        Add a new model configuration to the system
        :return: True if the action ran successfully
        """
        try:
            # build a WrfConfig object
            configuration_name: str = self.request['configuration_name']

            # check if the configuration with the name already exists
            existing: WrfConfig = get_config_from_system(configuration_name)
            if existing is None:
                self.errors.append('The configuration does not exist.')
                self.log.error(f'The configuration with name, {configuration_name}, does not exist.')
                return False

            # delete the model configuration from the system
            ok = delete_config_from_system(existing)
            if ok:
                self.response['model_config'] = existing.sanitized_data
            return ok
        except Exception as e:
            self.log.error('Failed to delete a model configuration to the system', e)
            self.errors.append('General error')
            return False


class UpdateModelConfiguration(Action):
    """
    Add a new model configuration to the system
    """
    def validate_request(self) -> bool:
        """
        Validate the request object
        :return: True if the request is valid, otherwise False
        """
        # expected parameters
        required = ['model_config']
        optional = []

        # validate the request
        return self.check_request_fields(required, optional)

    def perform_action(self) -> bool:
        """
        Add a new model configuration to the system
        :return: True if the action ran successfully
        """
        try:
            # build a WrfConfig object
            config: WrfConfig = WrfConfig(self.request['model_config'])

            # in basic mode, the namelists are built here from the user's choices
            ok, _ = build_basic_configuration(self, config)
            if not ok:
                return False

            # validate the configuration data
            if not config.validate():
                self.errors.append('Configuration is invalid.')
                self.log.error('Invalid configuration data: ' + yaml.safe_dump(config.data, indent=2))
                return False

            # check if the configuration with the name already exists
            existing: WrfConfig = get_config_from_system(config.name)
            if existing is None:
                self.errors.append('The configuration does not exist and cannot be updated.')
                self.log.error(f'The configuration with name, {config.name}, does not exist.')
                return False

            # update the model configuration in the system
            ok = update_config_in_system(config)
            if ok:
                self.response['model_config'] = config.sanitized_data
            return ok
        except Exception as e:
            self.log.error('Failed to update a model configuration in the system', e)
            self.errors.append('General error')
            return False


class PreviewModelConfiguration(Action):
    """
    Build a basic-mode configuration without saving it.  The response has the nested domains (so the map can draw the
    outer ones when there is a problem), the problems found, and the namelists the user can download.
    """
    def validate_request(self) -> bool:
        """
        Validate the request object
        :return: True if the request is valid, otherwise False
        """
        required = ['model_config']
        optional = []
        return self.check_request_fields(required, optional)

    def perform_action(self) -> bool:
        """
        Put the domains, problems and namelists in the response
        :return: True if the request could be previewed (problems with the user's choices are reported in the
                 response, not as errors)
        """
        try:
            config: WrfConfig = WrfConfig(self.request['model_config'])
            if config.mode != WrfConfig.MODE_BASIC:
                self.errors.append('Only basic configurations can be previewed.')
                return False

            plan, messages = config.build_basic()
            self.response['problems'] = [asdict(problem) for problem in plan.problems] if plan is not None \
                else [{'message': message, 'domain_id': None} for message in messages]
            self.response['domains'] = [asdict(domain) for domain in plan.domains] if plan is not None else []
            if not messages:
                self.response['wps_namelist'] = config.wps_namelist
                self.response['wrf_namelist'] = config.wrf_namelist
                self.response['cores'] = config.cores
            return True
        except Exception as e:
            self.log.error('Failed to preview a model configuration', e)
            self.errors.append('General error')
            return False
