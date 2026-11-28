// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"

/**
 * Small exact tests between oriented boxes, segments and points (header only, no allocation).
 * Used by AMyHexBridge::FindGeometricTouch (the Burrower's capsules and rotor box against every bridge piece).
 *
 * Named, not anonymous: the unity build compiles several files together.
 */
namespace MyHexGeometry
{
	/** A box with three orthonormal axes. Extent = half size along each axis (>= 0). */
	struct FObb
	{
		FVector Center = FVector::ZeroVector;
		FVector Axes[3] = { FVector(1.0, 0.0, 0.0), FVector(0.0, 1.0, 0.0), FVector(0.0, 0.0, 1.0) };
		FVector Extent = FVector::ZeroVector;
	};

	/**
	 * LocalBox through LocalToWorld (an instance matrix times its component's, row vectors as UE's FMatrix). The
	 * matrix's scale goes into the extent. False for a zero-scaled axis (nothing there to touch). A sheared matrix (a
	 * non-uniform scale above a rotation) is not a box: the axes are then only nearly orthogonal.
	 */
	inline bool MakeObb(const FMatrix& LocalToWorld, const FBox& LocalBox, FObb& Out)
	{
		const FVector LocalExtent = LocalBox.GetExtent();
		const FVector ScaledAxes[3] = {
			LocalToWorld.GetScaledAxis(EAxis::X),
			LocalToWorld.GetScaledAxis(EAxis::Y),
			LocalToWorld.GetScaledAxis(EAxis::Z),
		};

		for (int32 Axis = 0; Axis < 3; ++Axis)
		{
			const double Length = ScaledAxes[Axis].Size();

			if (Length < 1.e-8)
			{
				return false;
			}

			Out.Axes[Axis] = ScaledAxes[Axis] / Length;
			Out.Extent[Axis] = LocalExtent[Axis] * Length;
		}

		Out.Center = FVector(LocalToWorld.TransformPosition(LocalBox.GetCenter()));
		return true;
	}

	/** A box at BoxToWorld's location and rotation (its scale is ignored) with HalfExtent (sign ignored), as AMyHexPlatform's box API takes it. */
	inline FObb MakeObb(const FTransform& BoxToWorld, const FVector& HalfExtent)
	{
		FObb Out;
		Out.Center = BoxToWorld.GetLocation();
		Out.Axes[0] = BoxToWorld.GetUnitAxis(EAxis::X);
		Out.Axes[1] = BoxToWorld.GetUnitAxis(EAxis::Y);
		Out.Axes[2] = BoxToWorld.GetUnitAxis(EAxis::Z);
		Out.Extent = HalfExtent.GetAbs();
		return Out;
	}

	/** Half size of the box's world axis-aligned bounds. */
	inline FVector GetReach(const FObb& Box)
	{
		return Box.Axes[0].GetAbs() * Box.Extent.X + Box.Axes[1].GetAbs() * Box.Extent.Y + Box.Axes[2].GetAbs() * Box.Extent.Z;
	}

	/** World axis-aligned bounds of the box. */
	inline FBox GetBounds(const FObb& Box)
	{
		const FVector Reach = GetReach(Box);
		return FBox(Box.Center - Reach, Box.Center + Reach);
	}

	/** Back from box coordinates (along Axes, from Center) to world. */
	inline FVector FromBoxSpace(const FObb& Box, const double Local[3])
	{
		return Box.Center + Box.Axes[0] * Local[0] + Box.Axes[1] * Local[1] + Box.Axes[2] * Local[2];
	}

	/** The point of the box (surface or inside) nearest Point; Point itself when it is inside. */
	inline FVector ClosestPointOnObb(const FObb& Box, const FVector& Point)
	{
		const FVector Offset = Point - Box.Center;
		double Local[3];

		for (int32 Axis = 0; Axis < 3; ++Axis)
		{
			Local[Axis] = FMath::Clamp(FVector::DotProduct(Offset, Box.Axes[Axis]), -Box.Extent[Axis], Box.Extent[Axis]);
		}

		return FromBoxSpace(Box, Local);
	}

	/** Squared distance from Point to the segment Start-End (a point when they are equal). */
	inline double PointSegmentDistanceSquared(const FVector& Point, const FVector& Start, const FVector& End)
	{
		const FVector Segment = End - Start;
		const double LengthSquared = Segment.SizeSquared();
		const double T = LengthSquared > 0.0 ? FMath::Clamp(FVector::DotProduct(Point - Start, Segment) / LengthSquared, 0.0, 1.0) : 0.0;
		return (Start + Segment * T - Point).SizeSquared();
	}

	/**
	 * Exact squared distance between the segment Start-End and the box (0 when the segment enters it), and the point of
	 * the box nearest the segment (OutOnBox; on the segment too when it enters).
	 *
	 * In box coordinates the segment is P(t) = P0 + t D, t in [0, 1], and the squared distance is
	 * f(t) = sum over the axes of max(0, |P_i(t)| - E_i)^2. f is convex and, between the (at most six) values of t where
	 * some P_i(t) crosses +-E_i, a single quadratic A t^2 + 2 B t + C, whose minimum on that piece is -B / A clamped to
	 * it. The smallest of those (at most seven pieces) is the minimum: no iteration, no tolerance.
	 */
	inline double SegmentObbDistanceSquared(const FObb& Box, const FVector& Start, const FVector& End, FVector& OutOnBox)
	{
		const FVector Offset = Start - Box.Center;
		const FVector Segment = End - Start;

		double P0[3];
		double D[3];
		double E[3];

		for (int32 Axis = 0; Axis < 3; ++Axis)
		{
			P0[Axis] = FVector::DotProduct(Offset, Box.Axes[Axis]);
			D[Axis] = FVector::DotProduct(Segment, Box.Axes[Axis]);
			E[Axis] = Box.Extent[Axis];
		}

		// Piece boundaries: 0, the crossings inside (0, 1), 1; sorted (insertion sort, at most eight)
		double Breaks[8];
		int32 NumBreaks = 0;
		Breaks[NumBreaks++] = 0.0;

		for (int32 Axis = 0; Axis < 3; ++Axis)
		{
			if (D[Axis] == 0.0)
			{
				continue;
			}

			for (const double Face : { -E[Axis], E[Axis] })
			{
				const double T = (Face - P0[Axis]) / D[Axis];

				if (T > 0.0 && T < 1.0)
				{
					Breaks[NumBreaks++] = T;
				}
			}
		}

		Breaks[NumBreaks++] = 1.0;

		for (int32 Index = 1; Index < NumBreaks - 1; ++Index)
		{
			const double Value = Breaks[Index];
			int32 Slot = Index;

			while (Slot > 1 && Breaks[Slot - 1] > Value)
			{
				Breaks[Slot] = Breaks[Slot - 1];
				--Slot;
			}

			Breaks[Slot] = Value;
		}

		auto DistanceSquaredAt = [&](const double T)
		{
			double Sum = 0.0;

			for (int32 Axis = 0; Axis < 3; ++Axis)
			{
				const double Excess = FMath::Abs(P0[Axis] + T * D[Axis]) - E[Axis];

				if (Excess > 0.0)
				{
					Sum += Excess * Excess;
				}
			}

			return Sum;
		};

		double BestT = 0.0;
		double BestDistanceSquared = DistanceSquaredAt(0.0);

		for (int32 Piece = 0; Piece + 1 < NumBreaks && BestDistanceSquared > 0.0; ++Piece)
		{
			const double T0 = Breaks[Piece];
			const double T1 = Breaks[Piece + 1];

			if (T1 <= T0)
			{
				continue;
			}

			// Which side of each slab the segment is on in this piece (the same all along it)
			const double TMid = 0.5 * (T0 + T1);
			double A = 0.0;
			double B = 0.0;

			for (int32 Axis = 0; Axis < 3; ++Axis)
			{
				const double PMid = P0[Axis] + TMid * D[Axis];

				if (PMid > E[Axis] || PMid < -E[Axis])
				{
					const double Face = PMid > E[Axis] ? E[Axis] : -E[Axis];
					A += D[Axis] * D[Axis];
					B += D[Axis] * (P0[Axis] - Face);
				}
			}

			// A = 0: no outside axis moves, f is constant on the piece
			const double T = A > 0.0 ? FMath::Clamp(-B / A, T0, T1) : T0;
			const double DistanceSquared = DistanceSquaredAt(T);

			if (DistanceSquared < BestDistanceSquared)
			{
				BestDistanceSquared = DistanceSquared;
				BestT = T;
			}
		}

		double Local[3];

		for (int32 Axis = 0; Axis < 3; ++Axis)
		{
			Local[Axis] = FMath::Clamp(P0[Axis] + BestT * D[Axis], -E[Axis], E[Axis]);
		}

		OutOnBox = FromBoxSpace(Box, Local);
		return BestDistanceSquared;
	}

	/**
	 * Do the two boxes overlap (touching counts)? The separating axis test on the 15 axes: each box's three, and the
	 * nine cross products of one axis of each (Ericson, Real-Time Collision Detection 4.4.1). The small epsilon on the
	 * rotation terms keeps nearly parallel edges (a cross product near zero) from reporting a false gap; it makes the
	 * test conservative by about a thousandth of a cm per metre of box.
	 */
	inline bool ObbsOverlap(const FObb& A, const FObb& B)
	{
		constexpr double Epsilon = 1.e-6;

		// B's axes in A's frame, and B's centre there
		double R[3][3];
		double AbsR[3][3];

		for (int32 I = 0; I < 3; ++I)
		{
			for (int32 J = 0; J < 3; ++J)
			{
				R[I][J] = FVector::DotProduct(A.Axes[I], B.Axes[J]);
				AbsR[I][J] = FMath::Abs(R[I][J]) + Epsilon;
			}
		}

		const FVector Offset = B.Center - A.Center;
		const double T[3] = {
			FVector::DotProduct(Offset, A.Axes[0]),
			FVector::DotProduct(Offset, A.Axes[1]),
			FVector::DotProduct(Offset, A.Axes[2]),
		};

		const double EA[3] = { A.Extent.X, A.Extent.Y, A.Extent.Z };
		const double EB[3] = { B.Extent.X, B.Extent.Y, B.Extent.Z };

		// A's axes
		for (int32 I = 0; I < 3; ++I)
		{
			const double ReachB = EB[0] * AbsR[I][0] + EB[1] * AbsR[I][1] + EB[2] * AbsR[I][2];

			if (FMath::Abs(T[I]) > EA[I] + ReachB)
			{
				return false;
			}
		}

		// B's axes
		for (int32 J = 0; J < 3; ++J)
		{
			const double ReachA = EA[0] * AbsR[0][J] + EA[1] * AbsR[1][J] + EA[2] * AbsR[2][J];
			const double Distance = T[0] * R[0][J] + T[1] * R[1][J] + T[2] * R[2][J];

			if (FMath::Abs(Distance) > ReachA + EB[J])
			{
				return false;
			}
		}

		// A_I x B_J
		for (int32 I = 0; I < 3; ++I)
		{
			const int32 I1 = (I + 1) % 3;
			const int32 I2 = (I + 2) % 3;

			for (int32 J = 0; J < 3; ++J)
			{
				const int32 J1 = (J + 1) % 3;
				const int32 J2 = (J + 2) % 3;

				const double ReachA = EA[I1] * AbsR[I2][J] + EA[I2] * AbsR[I1][J];
				const double ReachB = EB[J1] * AbsR[I][J2] + EB[J2] * AbsR[I][J1];
				const double Distance = T[I2] * R[I1][J] - T[I1] * R[I2][J];

				if (FMath::Abs(Distance) > ReachA + ReachB)
				{
					return false;
				}
			}
		}

		return true;
	}
}
