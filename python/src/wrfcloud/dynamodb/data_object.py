"""
A base class for objects that are saved in a database and sent to the web client
"""

import copy
from typing import List, Union

from wrfcloud.log import Logger


class DataObject:
    """
    A generic data object that can be persisted and serialized.  A subclass lists its fields in ALL_KEYS, and the
    fields to keep from the client in SANITIZE_KEYS.
    """
    # list of all fields of this data object
    ALL_KEYS: List[str] = []

    # list of fields to remove from the data before sending to a client
    SANITIZE_KEYS: List[str] = []

    # list of read-only fields that have no setter
    READ_ONLY: List[str] = []

    def __init__(self, data: Union[dict, None] = None):
        """
        Initialize the data object
        :param data: (optional) Initial values for the fields
        """
        # get a logger for this object
        self.log: Logger = Logger(self.__class__.__name__)

        # initialize the properties
        for key in self.ALL_KEYS:
            if key not in self.READ_ONLY:
                setattr(self, key, None)

        # initialize from data if provided
        if data is not None:
            self.data = data

    @property
    def data(self) -> dict:
        """
        Get the data dictionary
        :return: A dictionary with all attributes
        """
        data: dict = {key: getattr(self, key) for key in self.ALL_KEYS}

        # a field that holds data objects (alone, in a list, or in a dictionary) is converted too
        for key, value in data.items():
            if isinstance(value, DataObject):
                data[key] = value.data
            elif isinstance(value, (list, set)):
                data[key] = [item.data if isinstance(item, DataObject) else item for item in value]
            elif isinstance(value, dict):
                data[key] = {k: item.data if isinstance(item, DataObject) else item for k, item in value.items()}

        return data

    @data.setter
    def data(self, data: dict) -> None:
        """
        Set the full or partial set of attributes
        """
        self._set_from_dict(data)

    def _set_from_dict(self, data: dict) -> None:
        """
        Set the available properties from the data dictionary, leaving the others as they are
        :param data: Set from these values
        """
        for key in data:
            if key in self.ALL_KEYS and key not in self.READ_ONLY:
                setattr(self, key, data[key])

    def update(self, data: dict) -> None:
        """
        Update the data properties without overwriting anything not included
        :param data: New values for some of the fields
        """
        self._set_from_dict(data)

    @property
    def sanitized_data(self) -> Union[dict, None]:
        """
        Remove any fields that should not be passed back to the user client
        :return: Data dictionary with the SANITIZE_KEYS fields removed, or None if that failed
        """
        # get a copy of the data dictionary
        data = copy.deepcopy(self.data)

        try:
            # remove all the fields that should not be returned to the user
            for key in self.SANITIZE_KEYS:
                if key in data:
                    data.pop(key)
        except Exception as e:
            self.log.error(f'Failed to sanitize {self.__class__.__name__} data', e)
            return None
        return data
