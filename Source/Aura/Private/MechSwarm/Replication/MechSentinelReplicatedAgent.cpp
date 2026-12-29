// Mech Sentinel Swarm - replicated sentinel snapshot.

#include "MechSwarm/Replication/MechSentinelReplicatedAgent.h"

#include "MechSwarm/Sentinel/MechSentinelFragments.h"

#include UE_INLINE_GENERATED_CPP_BY_NAME(MechSentinelReplicatedAgent)

namespace MechSwarm::ReplicationPrivate
{
	constexpr float PositionTolerance = 1.f;
	constexpr float VelocityTolerance = 5.f;
}

FMechSentinelReplicatedData FMechSentinelReplicatedData::FromEntity(const FTransform& Transform, const FVector& InVelocity, const FMechSentinelStateFragment& StateFragment,
	const FMechSentinelAttributesFragment& Attributes, const FMechSentinelAttackFragment& Attack)
{
	FMechSentinelReplicatedData Data;
	Data.Position = Transform.GetLocation();
	Data.Velocity = InVelocity;
	Data.SetRotation(Transform.GetRotation());
	Data.State = uint8(StateFragment.State);
	Data.HealthByte = uint8(FMath::RoundToInt32(Attributes.GetHealthFraction() * 255.f));
	// A living sentinel never shows an empty bar because of rounding.
	if (Data.HealthByte == 0 && Attributes.Health > 0.f)
	{
		Data.HealthByte = 1;
	}
	Data.HitSerial = StateFragment.HitSerial;
	Data.AttackSerial = Attack.AttackSerial;
	Data.BuffMask = StateFragment.BuffMask;
	return Data;
}

void FMechSentinelReplicatedData::SetRotation(const FQuat& Rotation)
{
	const FRotator Rotator = Rotation.Rotator();
	Yaw = FRotator::CompressAxisToByte(Rotator.Yaw);
	Pitch = FRotator::CompressAxisToByte(Rotator.Pitch);
	Roll = FRotator::CompressAxisToByte(Rotator.Roll);
}

FQuat FMechSentinelReplicatedData::GetRotation() const
{
	return FRotator(FRotator::DecompressAxisFromByte(Pitch), FRotator::DecompressAxisFromByte(Yaw), FRotator::DecompressAxisFromByte(Roll)).Quaternion();
}

FVector FMechSentinelReplicatedData::PredictPosition(const float SecondsSinceSample) const
{
	return FVector(Position) + FVector(Velocity) * FMath::Clamp(SecondsSinceSample, 0.f, MaxExtrapolationTime);
}

bool FMechSentinelReplicatedData::DriftsFrom(const FMechSentinelReplicatedData& Sent, const float SecondsSinceSent, const float MaxPositionError,
	const float MaxRotationError) const
{
	if (FVector::DistSquared(FVector(Position), Sent.PredictPosition(SecondsSinceSent)) > FMath::Square(MaxPositionError))
	{
		return true;
	}

	// Clients ease toward the last rotation they got (no angular extrapolation).
	if (Yaw == Sent.Yaw && Pitch == Sent.Pitch && Roll == Sent.Roll)
	{
		return false;
	}
	return FMath::RadiansToDegrees(GetRotation().AngularDistance(Sent.GetRotation())) > MaxRotationError;
}

bool FMechSentinelReplicatedData::DiffersFrom(const FMechSentinelReplicatedData& Other) const
{
	using namespace MechSwarm::ReplicationPrivate;

	return HasDiscreteChange(Other)
		|| !Position.Equals(Other.Position, PositionTolerance)
		|| !Velocity.Equals(Other.Velocity, VelocityTolerance)
		|| Yaw != Other.Yaw
		|| Pitch != Other.Pitch
		|| Roll != Other.Roll;
}

bool FMechSentinelReplicatedData::HasDiscreteChange(const FMechSentinelReplicatedData& Other) const
{
	return State != Other.State
		|| HealthByte != Other.HealthByte
		|| HitSerial != Other.HitSerial
		|| AttackSerial != Other.AttackSerial
		|| BuffMask != Other.BuffMask;
}
