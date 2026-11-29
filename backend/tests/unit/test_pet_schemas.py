import pytest
from pydantic import ValidationError

from app.modules.pets.schemas import (
    PetCreateRequest,
    PetLostModeRequest,
    PetUpdateRequest,
    PetVisibilityUpdateRequest,
)


def test_pet_create_request_valid() -> None:
    req = PetCreateRequest(
        name="Bella",
        species="dog",
        breed="Golden Retriever",
        age_display="3 years",
        gender="female",
        coat_colour="Golden",
        medical_information="Allergic to chicken",
        care_instructions="Feed twice daily",
    )
    assert req.name == "Bella"
    assert req.species == "dog"
    assert req.breed == "Golden Retriever"


def test_pet_create_request_validation_failure() -> None:
    # Name cannot be empty
    with pytest.raises(ValidationError):
        PetCreateRequest(name="", species="dog")

    # Name is required
    with pytest.raises(ValidationError):
        PetCreateRequest.model_validate({"species": "dog"})


def test_pet_update_request_partial() -> None:
    req = PetUpdateRequest(breed="Labrador Retriever")
    assert req.breed == "Labrador Retriever"
    assert req.name is None
    assert req.species is None


def test_pet_lost_mode_request() -> None:
    req = PetLostModeRequest(
        status="lost",
        lost_message="Please call immediately if found!",
    )
    assert req.status == "lost"
    assert req.lost_message == "Please call immediately if found!"


def test_pet_visibility_update_request() -> None:
    req = PetVisibilityUpdateRequest(
        visibility={
            "breed": True,
            "medical_information": False,
            "care_instructions": True,
        }
    )
    assert req.visibility["breed"] is True
    assert req.visibility["medical_information"] is False
