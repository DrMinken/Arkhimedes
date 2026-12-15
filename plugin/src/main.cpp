// LivePositions: writes online players' positions to a JSON file every few seconds
// for the LAN stats map, plus a JSON-lines event log (crafting, kills/deaths, structures,
// harvested resources). No network access, no player IDs.
#include "API/ARK/Ark.h"
#include "json.hpp"

#include <filesystem>
#include <fstream>
#include <chrono>
#include <map>
#include <tuple>

namespace
{
	constexpr const wchar_t* TimerId = L"LivePositions";
	int g_interval = 2;
	int g_tick = 0;
	long long g_dumps = 0;
	std::filesystem::path g_out;
	std::filesystem::path g_events;
	bool g_eventsOn = true;
	bool g_craftEventsOn = false;
	bool g_killEventsOn = false;
	bool g_structureEventsOn = false;
	bool g_resourceTrackingOn = false;
	bool g_breedingTrackingOn = false;
	bool g_timeTrackingOn = false;
	bool g_weatherTrackingOn = false;
	bool g_playerDetailsOn = false;
	long long g_seq = 0;
	long long g_boot = 0;
	std::vector<nlohmann::json> g_pending;
	std::vector<APrimalDinoCharacter*> g_babies;
	std::vector<APrimalDinoCharacter*> g_gestating;
	// grouped per flush: building 40 walls or crafting 200 arrows becomes one event each
	std::map<std::tuple<std::string, std::string, std::string, std::string>, nlohmann::json> g_grouped;

	long long Now()
	{
		return std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count();
	}

	std::string U8(const FString& s)
	{
		return s.IsEmpty() ? std::string() : AsaApi::Tools::Utf8Encode(*s);
	}

	void LoadConfig()
	{
		const auto dir = std::filesystem::path(AsaApi::Tools::GetCurrentDir()) / "ArkApi" / "Plugins" / "LivePositions";
		g_out = dir / "live.json";
		g_events = dir / "events.jsonl";
		try
		{
			std::ifstream f(dir / "config.json");
			if (f.good())
			{
				const auto cfg = nlohmann::json::parse(f);
				g_interval = std::clamp(cfg.value("IntervalSeconds", 2), 1, 60);
				g_eventsOn = cfg.value("Events", true);
				g_craftEventsOn = cfg.value("CraftingEvents", false);
				g_killEventsOn = cfg.value("KillEvents", false);
				g_structureEventsOn = cfg.value("StructureEvents", false);
				g_resourceTrackingOn = cfg.value("ResourceTracking", false);
				g_breedingTrackingOn = cfg.value("BreedingTracking", false);
				g_timeTrackingOn = cfg.value("TimeTracking", false);
				g_weatherTrackingOn = cfg.value("WeatherTracking", false);
				g_playerDetailsOn = cfg.value("PlayerDetails", false);
				if (cfg.contains("OutputFile"))
					g_out = cfg["OutputFile"].get<std::string>();
			}
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->warn("LivePositions: bad config.json ({}), using defaults", e.what());
		}
	}

	nlohmann::json Describe(AActor* a);

	float Num(float v)
	{
		return std::isfinite(v) ? std::round(v * 100.0f) / 100.0f : 0.0f;
	}

	// level, XP, stats with invested points, and equipped gear - what the in-game inventory screen shows
	nlohmann::json PlayerDetail(AShooterCharacter* ch)
	{
		nlohmann::json d = nlohmann::json::object();
		d["female"] = ch->IsFemale();
		{
			// character-creator sliders (offsets from default, -0.5..0.5) and skin/hair/eye colours
			const float* bones = ch->RawBoneModifiersField()();
			d["body"] = nlohmann::json::array();
			for (int i = 0; i < 26; ++i)
				d["body"].push_back(Num(bones[i]));
			const FLinearColor* col = ch->BodyColorsField()();
			d["colors"] = nlohmann::json::array();
			for (int i = 0; i < 4; ++i)
				d["colors"].push_back({ Num(col[i].R), Num(col[i].G), Num(col[i].B) });
		}
		if (UPrimalCharacterStatusComponent* st = ch->MyCharacterStatusComponentField())
		{
			d["level"] = st->GetCharacterLevel();
			d["xp"] = Num(st->ExperiencePointsField());
			d["xp_next"] = Num(st->GetExperienceRequiredForNextLevelUp());
			d["points"] = st->GetNumLevelUpsAvailable();
			static const std::pair<int, const char*> keys[] = {
				{0, "health"}, {1, "stamina"}, {2, "torpidity"}, {3, "oxygen"}, {4, "food"}, {5, "water"},
				{7, "weight"}, {8, "melee"}, {9, "speed"}, {10, "fortitude"}, {11, "crafting"} };
			float* cur = st->CurrentStatusValuesField()();
			float* max = st->MaxStatusValuesField()();
			unsigned __int8* pts = st->NumberOfLevelUpPointsAppliedField()();
			nlohmann::json stats = nlohmann::json::object();
			for (const auto& [i, k] : keys)
				stats[k] = { {"cur", Num(cur[i])}, {"max", Num(max[i])}, {"pts", static_cast<int>(pts[i])} };
			d["stats"] = std::move(stats);
		}
		if (UPrimalInventoryComponent* inv = ch->MyInventoryComponentField())
		{
			nlohmann::json gear = nlohmann::json::array();
			for (UPrimalItem* item : inv->EquippedItemsField())
			{
				if (!item)
					continue;
				gear.push_back({ {"slot", static_cast<int>(*reinterpret_cast<unsigned char*>(&item->MyEquipmentTypeField()))},
				                 {"name", U8(item->DescriptiveNameBaseField())},
				                 {"quality", static_cast<int>(item->ItemQualityIndexField())},
				                 {"rating", Num(item->ItemRatingField())},
				                 {"dur", Num(item->GetDurabilityPercentage())} });
			}
			d["gear"] = std::move(gear);
		}
		return d;
	}
	void AddLoc(nlohmann::json& e, AActor* a);

	// map name and the map's own GPS settings, so the web map calibrates itself on any map (incl. mods)
	nlohmann::json g_mapInfo;
	const nlohmann::json& MapInfo(UWorld* world)
	{
		if (!g_mapInfo.is_null())
			return g_mapInfo;
		try
		{
			FString mapName;
			world->GetMapName(&mapName);
			nlohmann::json info = { {"map", U8(mapName)}, {"geo", nullptr} };
			if (auto* ws = static_cast<APrimalWorldSettings*>(world->GetWorldSettings(false, true)))
				info["geo"] = { {"lat_origin", ws->LatitudeOriginField()}, {"lat_scale", ws->LatitudeScaleField()},
				                {"lon_origin", ws->LongitudeOriginField()}, {"lon_scale", ws->LongitudeScaleField()} };
			if (!info["map"].get<std::string>().empty())
			{
				Log::GetLog()->info("LivePositions: map {} geo {}", info["map"].get<std::string>(), info["geo"].dump());
				g_mapInfo = std::move(info);
			}
			return g_mapInfo;
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->warn("LivePositions: could not read map info ({})", e.what());
			g_mapInfo = { {"map", nullptr}, {"geo", nullptr} };
			return g_mapInfo;
		}
	}

	void Dump()
	{
		UWorld* world = AsaApi::GetApiUtils().GetWorld();
		if (!world)
			return;

		++g_dumps;
		nlohmann::json players = nlohmann::json::array();
		ADayCycleManager* dayCycle = nullptr;
		if (g_timeTrackingOn || g_weatherTrackingOn)
		{
			try { dayCycle = UPrimalGlobals::GetDayCycleManager(world); }
			catch (const std::exception& e) { Log::GetLog()->warn("LivePositions: no day cycle ({})", e.what()); }
		}
		for (TWeakObjectPtr<APlayerController> weak : world->PlayerControllerListField())
		{
			try
			{
				auto* pc = static_cast<AShooterPlayerController*>(weak.Get());
				if (!pc)
					continue;
				nlohmann::json p;
				p["name"] = U8(AsaApi::IApiUtils::GetCharacterName(pc));
				p["tribe"] = U8(pc->GetTribeName());
				AShooterCharacter* ch = pc->GetPlayerCharacter();
				if (!ch || ch->IsDead())
				{
					p["dead"] = true;
				}
				else
				{
					// AActor::GetActorLocation (native) - the cached ComponentToWorld field went stale under AsaApi 2.11
					FVector loc(0, 0, 0);
					ch->GetActorLocation(&loc);
					p["x"] = std::round(loc.X);
					p["y"] = std::round(loc.Y);
					p["z"] = std::round(loc.Z);
					if (g_weatherTrackingOn && dayCycle)
					{
						const float temp = dayCycle->GetTemperatureAtLocation(&loc, ch);
						if (std::isfinite(temp))
							p["temp"] = std::round(temp * 10.0f) / 10.0f;
						p["rain"] = dayCycle->IsRainingAtLocation(&loc);
						const float wind = dayCycle->GetWindSpeedAtLocation(&loc, ch);
						if (std::isfinite(wind))
							p["wind"] = Num(wind);
					}
					if (g_playerDetailsOn)
					{
						if (ABiomeZoneVolume* zone = ch->MyBiomeZoneVolumeField())
							p["zone"] = U8(zone->BiomeZoneNameField());
						// stats and gear change slowly - every ~10 s is plenty
						if (g_dumps % std::max(1, 10 / g_interval) == 0)
						{
							try { p["detail"] = PlayerDetail(ch); }
							catch (const std::exception& e) { Log::GetLog()->warn("LivePositions: no player detail ({})", e.what()); }
						}
					}
					if (APrimalDinoCharacter* dino = ch->GetRidingDino())
					{
						p["riding"] = U8(dino->DescriptiveNameField());
						p["riding_name"] = U8(dino->TamedNameField());
					}
				}
				players.push_back(std::move(p));
			}
			catch (const std::exception& e)
			{
				Log::GetLog()->warn("LivePositions: skipped a player ({})", e.what());
			}
		}

		nlohmann::json dayTime = nullptr;
		if (g_timeTrackingOn && dayCycle)
		{
			try
			{
				const float raw = dayCycle->CurrentTimeField();
				if (std::isfinite(raw))
				{
					// CurrentTime unit differs per build: fraction of day, hours, or seconds of day.
					float hours = raw >= 0.0f && raw <= 1.0f ? raw * 24.0f : raw <= 24.0f ? raw : raw / 3600.0f;
					if (hours >= 0.0f && hours <= 24.0f)
					{
						int minutes = static_cast<int>(std::round(hours * 60.0f)) % (24 * 60);
						FString day;
						dayCycle->GetDayNumberString(&day, true);
						dayTime = { {"day", U8(day)}, {"hour", minutes / 60}, {"minute", minutes % 60}, {"raw", raw} };
					}
					else
					{
						static bool logged = false;
						if (!logged) { logged = true; Log::GetLog()->warn("LivePositions: unexpected island time value {}", raw); }
					}
				}
			}
			catch (const std::exception& e)
			{
				Log::GetLog()->warn("LivePositions: could not read island time ({})", e.what());
			}
		}

		nlohmann::json weather = nullptr;
		if (g_weatherTrackingOn && dayCycle)
		{
			try
			{
				auto num = [](float v) { return std::isfinite(v) ? nlohmann::json(std::round(v * 1000.0f) / 1000.0f) : nlohmann::json(nullptr); };
				weather = { {"raining", dayCycle->bIsRainingField()}, {"snowing", dayCycle->bLastReplicatedIsSnowingField()},
				            {"rain", num(dayCycle->RainAmountField())}, {"snow", num(dayCycle->SnowAmountField())},
				            {"fog", num(dayCycle->SkyWeatherSequenceBlend_FogField())},
				            {"hot", num(dayCycle->SkyWeatherSequenceBlend_HotField())},
				            {"cold", num(dayCycle->SkyWeatherSequenceBlend_ColdField())},
				            {"base_temp", num(dayCycle->BaseTemperatureField())} };
			}
			catch (const std::exception& e)
			{
				Log::GetLog()->warn("LivePositions: could not read weather ({})", e.what());
			}
		}

		nlohmann::json breeding = { {"sampled", Now()}, {"babies", nlohmann::json::array()},
		                            {"gestating", nlohmann::json::array()} };
		if (g_breedingTrackingOn)
		{
			auto sample = [](auto& tracked, nlohmann::json& out, bool babies)
			{
				for (auto it = tracked.begin(); it != tracked.end();)
				{
					APrimalDinoCharacter* dino = *it;
					if (!dino || (babies && !dino->IsBaby()))
					{
						it = tracked.erase(it);
						continue;
					}
					try
					{
						nlohmann::json entry = Describe(dino);
						if (babies)
						{
							const float age = dino->GetBabyAge();
							if (std::isfinite(age) && age >= 0.0f && age <= 1.0f)
								entry["progress"] = age;
						}
						else
						{
							const float progress = dino->BabyGestationProgressField();
							if (std::isfinite(progress) && progress >= 0.0f && progress <= 1.0f)
								entry["progress"] = progress;
						}
						AddLoc(entry, dino);
						out.push_back(std::move(entry));
						++it;
					}
					catch (const std::exception& e)
					{
						Log::GetLog()->warn("LivePositions: skipped a breeding entry ({})", e.what());
						++it;
					}
				}
			};
			sample(g_babies, breeding["babies"], true);
			sample(g_gestating, breeding["gestating"], false);
		}

		const auto now = std::chrono::duration_cast<std::chrono::seconds>(
			std::chrono::system_clock::now().time_since_epoch()).count();
		const nlohmann::json& info = MapInfo(world);
		const nlohmann::json doc = { {"t", now}, {"interval", g_interval}, {"players", players},
		                             {"day_time", dayTime}, {"weather", weather}, {"breeding", breeding},
		                             {"map", info.value("map", nlohmann::json())}, {"geo", info.value("geo", nlohmann::json())} };

		std::error_code ec;
		const auto tmp = std::filesystem::path(g_out).concat(".tmp");
		{
			std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
			if (!f)
				return;
			f << doc.dump();
		}
		std::filesystem::rename(tmp, g_out, ec);
	}

	// ---------- events ----------
	std::string ShortClass(UObjectBase* o)
	{
		// "Blueprint'/Game/.../ProjArrow_Tranq_BP.ProjArrow_Tranq_BP'" -> "ProjArrow Tranq"
		std::string b = U8(AsaApi::IApiUtils::GetBlueprint(o));
		if (auto i = b.find_last_of('.'); i != std::string::npos)
			b = b.substr(i + 1);
		while (!b.empty() && (b.back() == '\'' || b.back() == '"'))
			b.pop_back();
		for (const char* suf : {"_C", "_BP", "_Character", "_Base"})
			if (b.size() > strlen(suf) && b.compare(b.size() - strlen(suf), strlen(suf), suf) == 0)
				b.erase(b.size() - strlen(suf));
		for (auto& c : b)
			if (c == '_')
				c = ' ';
		return b;
	}

	int Level(APrimalCharacter* c)
	{
		UPrimalCharacterStatusComponent* st = c ? c->MyCharacterStatusComponentField() : nullptr;
		return st ? st->GetCharacterLevel() : 0;
	}

	void AddLoc(nlohmann::json& e, AActor* a)
	{
		if (!a)
			return;
		FVector loc(0, 0, 0);
		a->GetActorLocation(&loc);
		e["x"] = std::round(loc.X);
		e["y"] = std::round(loc.Y);
		e["z"] = std::round(loc.Z);
	}

	// who/what an actor is: player, tame, wild dino, structure or something else (fall damage, explosions...)
	nlohmann::json Describe(AActor* a)
	{
		nlohmann::json d = nlohmann::json::object();
		if (!a)
			return d;
		if (a->IsA(AShooterCharacter::StaticClass()))
		{
			auto* sc = static_cast<AShooterCharacter*>(a);
			d["kind"] = "player";
			d["name"] = U8(sc->PlayerNameField());
			d["tribe"] = U8(sc->TribeNameField());
			d["level"] = Level(sc);
			if (APrimalDinoCharacter* r = sc->GetRidingDino())
				d["riding"] = U8(r->DescriptiveNameField());
		}
		else if (a->IsA(APrimalDinoCharacter::StaticClass()))
		{
			auto* dn = static_cast<APrimalDinoCharacter*>(a);
			const bool tamed = dn->TamingTeamIDField() != 0;
			d["kind"] = tamed ? "tame" : "wild";
			d["species"] = U8(dn->DescriptiveNameField());
			d["level"] = Level(dn);
			if (tamed)
			{
				d["name"] = U8(dn->TamedNameField());
				std::string tr = U8(dn->TribeNameField());
				d["tribe"] = tr.empty() ? U8(dn->TamerStringField()) : tr;
			}
		}
		else if (a->IsA(APrimalStructure::StaticClass()))
		{
			auto* st = static_cast<APrimalStructure*>(a);
			FString n;
			st->GetDescriptiveName(&n);
			d["kind"] = "structure";
			d["name"] = U8(n);
			d["tribe"] = U8(st->OwnerNameField());
		}
		else
		{
			d["kind"] = "other";
			d["name"] = ShortClass(a);
		}
		return d;
	}

	nlohmann::json DescribeKiller(AController* killer, AActor* causer)
	{
		if (killer && killer->IsA(AShooterPlayerController::StaticClass()))
		{
			auto* pc = static_cast<AShooterPlayerController*>(killer);
			if (AShooterCharacter* ch = pc->GetPlayerCharacter())
			{
				nlohmann::json d = Describe(ch);
				if (causer && causer != ch && !causer->IsA(APrimalDinoCharacter::StaticClass()))
					d["with"] = ShortClass(causer);
				return d;
			}
			return { {"kind", "player"}, {"name", U8(AsaApi::IApiUtils::GetCharacterName(pc))}, {"tribe", U8(pc->GetTribeName())} };
		}
		if (killer)
			if (APawn* pawn = killer->PawnField().Get())
				return Describe(pawn);
		return Describe(causer);
	}

	void Emit(nlohmann::json e)
	{
		if (!g_eventsOn)
			return;
		e["t"] = Now();
		e["id"] = fmt::format("lp-{}-{}", g_boot, ++g_seq);
		g_pending.push_back(std::move(e));
	}

	void Group(const std::string& type, const std::string& a, const std::string& b, const std::string& c,
	           nlohmann::json e, int qty)
	{
		if (!g_eventsOn)
			return;
		auto [it, fresh] = g_grouped.try_emplace({type, a, b, c}, std::move(e));
		if (fresh)
			it->second["type"] = type, it->second["qty"] = 0;
		it->second["qty"] = it->second["qty"].get<int>() + qty;
	}

	void FlushEvents()
	{
		for (auto& [k, e] : g_grouped)
			Emit(std::move(e));
		g_grouped.clear();
		if (g_pending.empty())
			return;
		std::error_code ec;
		if (std::filesystem::exists(g_events, ec) && std::filesystem::file_size(g_events, ec) > 4'000'000)
			std::filesystem::rename(g_events, std::filesystem::path(g_events).concat(".1"), ec);
		std::ofstream f(g_events, std::ios::binary | std::ios::app);
		for (const auto& e : g_pending)
			f << e.dump(-1, ' ', false, nlohmann::json::error_handler_t::replace) << '\n';
		g_pending.clear();
	}

	DECLARE_HOOK(APrimalCharacter_Die, bool, APrimalCharacter*, float, FDamageEvent*, AController*, AActor*);
	bool Hook_APrimalCharacter_Die(APrimalCharacter* _this, float dmg, FDamageEvent* ev, AController* killer, AActor* causer)
	{
		nlohmann::json e;
		bool want = false;
		try
		{
			if (_this && !_this->IsDead())
			{
				e = { {"type", "kill"}, {"victim", Describe(_this)}, {"killer", DescribeKiller(killer, causer)} };
				AddLoc(e, _this);
				const std::string vk = e["victim"].value("kind", ""), kk = e["killer"].value("kind", "");
				want = vk == "player" || vk == "tame" || kk == "player" || kk == "tame";  // skip wild-vs-wild
			}
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->warn("LivePositions kill event: {}", e.what());
			want = false;
		}
		const bool died = APrimalCharacter_Die_original(_this, dmg, ev, killer, causer);
		if (died && want)
			Emit(std::move(e));
		return died;
	}

	DECLARE_HOOK(APrimalStructure_Die, bool, APrimalStructure*, float, FDamageEvent*, AController*, AActor*);
	bool Hook_APrimalStructure_Die(APrimalStructure* _this, float dmg, FDamageEvent* ev, AController* killer, AActor* causer)
	{
		nlohmann::json s, k;
		try
		{
			s = Describe(_this);
			k = DescribeKiller(killer, causer);
		}
		catch (const std::exception&) {}
		const bool died = APrimalStructure_Die_original(_this, dmg, ev, killer, causer);
		if (died && s.contains("name"))
		{
			nlohmann::json e = { {"structure", s["name"]}, {"tribe", s.value("tribe", "")}, {"killer", k} };
			AddLoc(e, _this);
			Group("destroyed", s["name"], s.value("tribe", ""), k.dump(), std::move(e), 1);
		}
		return died;
	}

	DECLARE_HOOK(APrimalDinoCharacter_BeginPlay, void, APrimalDinoCharacter*);
	void Hook_APrimalDinoCharacter_BeginPlay(APrimalDinoCharacter* _this)
	{
		APrimalDinoCharacter_BeginPlay_original(_this);
		if (!g_breedingTrackingOn || !_this)
			return;
		try
		{
			if (_this->TamingTeamIDField() != 0 && _this->IsBaby())
			{
				if (std::find(g_babies.begin(), g_babies.end(), _this) == g_babies.end())
					g_babies.push_back(_this);
				const auto dino = Describe(_this);
				Emit({ {"type", "birth"}, {"dino", dino.value("name", dino.value("species", "creature"))},
				       {"species", dino.value("species", "creature")}, {"tribe", dino.value("tribe", "")} });
			}
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->warn("LivePositions breeding event: {}", e.what());
		}
	}

	DECLARE_HOOK(APrimalDinoCharacter_BPOnGestationChange, void, APrimalDinoCharacter*, bool);
	void Hook_APrimalDinoCharacter_BPOnGestationChange(APrimalDinoCharacter* _this, bool gestating)
	{
		APrimalDinoCharacter_BPOnGestationChange_original(_this, gestating);
		if (!g_breedingTrackingOn || !_this || _this->TamingTeamIDField() == 0)
			return;
		auto found = std::find(g_gestating.begin(), g_gestating.end(), _this);
		if (gestating && found == g_gestating.end())
			g_gestating.push_back(_this);
		else if (!gestating && found != g_gestating.end())
			g_gestating.erase(found);
		if (gestating)
		{
			try
			{
				const auto dino = Describe(_this);
				Emit({ {"type", "gestation"}, {"dino", dino.value("name", dino.value("species", "creature"))},
				       {"species", dino.value("species", "creature")}, {"tribe", dino.value("tribe", "")} });
			}
			catch (const std::exception& e)
			{
				Log::GetLog()->warn("LivePositions gestation event: {}", e.what());
			}
		}
	}

	DECLARE_HOOK(APrimalCharacter_Destroyed, void, APrimalCharacter*);
	void Hook_APrimalCharacter_Destroyed(APrimalCharacter* _this)
	{
		if (g_breedingTrackingOn && _this && _this->IsA(APrimalDinoCharacter::StaticClass()))
		{
			auto* dino = static_cast<APrimalDinoCharacter*>(_this);
			std::erase(g_babies, dino);
			std::erase(g_gestating, dino);
		}
		APrimalCharacter_Destroyed_original(_this);
	}

	DECLARE_HOOK(AShooterPlayerController_PlacedStructure, void, AShooterPlayerController*, APrimalStructure*);
	void Hook_AShooterPlayerController_PlacedStructure(AShooterPlayerController* _this, APrimalStructure* st)
	{
		AShooterPlayerController_PlacedStructure_original(_this, st);
		try
		{
			if (_this && st)
			{
				FString n;
				st->GetDescriptiveName(&n);
				const std::string player = U8(AsaApi::IApiUtils::GetCharacterName(_this)), name = U8(n);
				nlohmann::json e = { {"player", player}, {"tribe", U8(_this->GetTribeName())}, {"structure", name} };
				AddLoc(e, st);
				Group("build", player, name, "", std::move(e), 1);
			}
		}
		catch (const std::exception&) {}
	}

	DECLARE_HOOK(UPrimalInventoryComponent_NotifyCraftedItem, void, UPrimalInventoryComponent*, UPrimalItem*);
	void Hook_UPrimalInventoryComponent_NotifyCraftedItem(UPrimalInventoryComponent* _this, UPrimalItem* item)
	{
		UPrimalInventoryComponent_NotifyCraftedItem_original(_this, item);
		try
		{
			if (!_this || !item)
				return;
			std::string player, tribe, station;
			if (AShooterPlayerController* pc = _this->GetOwnerController())
			{
				player = U8(AsaApi::IApiUtils::GetCharacterName(pc));
				tribe = U8(pc->GetTribeName());
			}
			if (AActor* owner = item->GetOwnerActor())
			{
				if (owner->IsA(APrimalStructure::StaticClass()))
				{
					nlohmann::json d = Describe(owner);
					station = d.value("name", "");
					if (tribe.empty())
						tribe = d.value("tribe", "");
				}
				else if (owner->IsA(APrimalDinoCharacter::StaticClass()))
				{
					station = U8(static_cast<APrimalDinoCharacter*>(owner)->DescriptiveNameField());
				}
			}
			if (player.empty())
				player = U8(item->CrafterCharacterNameField());
			if (player == "Unknown")
				player.clear();
			const std::string name = U8(item->DescriptiveNameBaseField());
			if (name.empty())
				return;
			// NotifyCraftedItem can receive the entire destination stack after merging.
			Group("craft", player, name, station,
			      { {"player", player}, {"tribe", tribe}, {"item", name}, {"station", station},
			        {"unit", "completion"} }, 1);
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->warn("LivePositions: could not record crafting completion: {}", e.what());
		}
	}

	DECLARE_HOOK(UPrimalHarvestingComponent_HandleHarvestingMilestones, void, UPrimalHarvestingComponent*,
	             AShooterPlayerController*, UPrimalItem*, int);
	void Hook_UPrimalHarvestingComponent_HandleHarvestingMilestones(UPrimalHarvestingComponent* _this,
	                                                               AShooterPlayerController* pc,
	                                                               UPrimalItem* item, int quantity)
	{
		UPrimalHarvestingComponent_HandleHarvestingMilestones_original(_this, pc, item, quantity);
		if (!g_resourceTrackingOn || !pc || !item || quantity <= 0)
			return;
		try
		{
			AShooterCharacter* ch = pc->GetPlayerCharacter();
			if (!ch || ch->IsDead())
				return;
			const std::string name = U8(item->DescriptiveNameBaseField());
			if (name.empty())
				return;
			nlohmann::json e = { {"type", "resource"}, {"item", name}, {"qty", quantity},
			                     {"player", U8(AsaApi::IApiUtils::GetCharacterName(pc))},
			                     {"tribe", U8(pc->GetTribeName())} };
			AddLoc(e, ch);
			if (UWorld* world = AsaApi::GetApiUtils().GetWorld())
			{
				FString mapName;
				world->GetMapName(&mapName);
				const std::string map = U8(mapName);
				if (!map.empty())
					e["map"] = map;
			}
			Emit(std::move(e));
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->warn("LivePositions resource event: {}", e.what());
		}
	}

	void OnTimer()
	{
		try
		{
			FlushEvents();
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->error("LivePositions events: {}", e.what());
		}
		if (++g_tick < g_interval)
			return;
		g_tick = 0;
		try
		{
			Dump();
		}
		catch (const std::exception& e)
		{
			Log::GetLog()->error("LivePositions: {}", e.what());
		}
	}
}

extern "C" __declspec(dllexport) void Plugin_Init()
{
	Log::Get().Init("LivePositions");
	LoadConfig();
	g_boot = Now();
	AsaApi::GetCommands().AddOnTimerCallback(TimerId, &OnTimer);
	if (g_eventsOn)
	{
		auto& h = AsaApi::GetHooks();
		if (g_craftEventsOn)
		{
			h.SetHook("UPrimalInventoryComponent.NotifyCraftedItem(UPrimalItem*)", &Hook_UPrimalInventoryComponent_NotifyCraftedItem,
			          &UPrimalInventoryComponent_NotifyCraftedItem_original);
			Log::GetLog()->info("LivePositions: crafting event hook enabled");
		}
		if (g_resourceTrackingOn)
		{
			h.SetHook("UPrimalHarvestingComponent.HandleHarvestingMilestones(AShooterPlayerController*,UPrimalItem*,int)",
			          &Hook_UPrimalHarvestingComponent_HandleHarvestingMilestones,
			          &UPrimalHarvestingComponent_HandleHarvestingMilestones_original);
			Log::GetLog()->info("LivePositions: resource tracking hook enabled");
		}
		if (g_killEventsOn)
		{
			h.SetHook("APrimalCharacter.Die(float,FDamageEvent&,AController*,AActor*)",
			          &Hook_APrimalCharacter_Die, &APrimalCharacter_Die_original);
			Log::GetLog()->info("LivePositions: character kill event hook enabled");
		}
		if (g_structureEventsOn)
		{
			h.SetHook("APrimalStructure.Die(float,FDamageEvent&,AController*,AActor*)",
			          &Hook_APrimalStructure_Die, &APrimalStructure_Die_original);
			h.SetHook("AShooterPlayerController.PlacedStructure(APrimalStructure*)",
			          &Hook_AShooterPlayerController_PlacedStructure, &AShooterPlayerController_PlacedStructure_original);
			Log::GetLog()->info("LivePositions: structure event hooks enabled");
		}
		Log::GetLog()->info("LivePositions: event log {}", g_events.string());
	}
	if (g_breedingTrackingOn)
	{
		auto& h = AsaApi::GetHooks();
		h.SetHook("APrimalDinoCharacter.BeginPlay()", &Hook_APrimalDinoCharacter_BeginPlay,
		          &APrimalDinoCharacter_BeginPlay_original);
		h.SetHook("APrimalDinoCharacter.BPOnGestationChange(bool)",
		          &Hook_APrimalDinoCharacter_BPOnGestationChange,
		          &APrimalDinoCharacter_BPOnGestationChange_original);
		h.SetHook("APrimalCharacter.Destroyed()", &Hook_APrimalCharacter_Destroyed,
		          &APrimalCharacter_Destroyed_original);
		Log::GetLog()->info("LivePositions: breeding tracking hooks enabled");
	}
	Log::GetLog()->info("LivePositions: writing {} every {}s", g_out.string(), g_interval);
}

extern "C" __declspec(dllexport) void Plugin_Unload()
{
	AsaApi::GetCommands().RemoveOnTimerCallback(TimerId);
	if (g_eventsOn)
	{
		auto& h = AsaApi::GetHooks();
		if (g_craftEventsOn)
			h.DisableHook("UPrimalInventoryComponent.NotifyCraftedItem(UPrimalItem*)", &Hook_UPrimalInventoryComponent_NotifyCraftedItem);
		if (g_resourceTrackingOn)
			h.DisableHook("UPrimalHarvestingComponent.HandleHarvestingMilestones(AShooterPlayerController*,UPrimalItem*,int)",
			              &Hook_UPrimalHarvestingComponent_HandleHarvestingMilestones);
		if (g_killEventsOn)
			h.DisableHook("APrimalCharacter.Die(float,FDamageEvent&,AController*,AActor*)", &Hook_APrimalCharacter_Die);
		if (g_structureEventsOn)
		{
			h.DisableHook("APrimalStructure.Die(float,FDamageEvent&,AController*,AActor*)", &Hook_APrimalStructure_Die);
			h.DisableHook("AShooterPlayerController.PlacedStructure(APrimalStructure*)",
			              &Hook_AShooterPlayerController_PlacedStructure);
		}
		try { FlushEvents(); } catch (const std::exception&) {}
	}
	if (g_breedingTrackingOn)
	{
		auto& h = AsaApi::GetHooks();
		h.DisableHook("APrimalDinoCharacter.BeginPlay()", &Hook_APrimalDinoCharacter_BeginPlay);
		h.DisableHook("APrimalDinoCharacter.BPOnGestationChange(bool)",
		              &Hook_APrimalDinoCharacter_BPOnGestationChange);
		h.DisableHook("APrimalCharacter.Destroyed()", &Hook_APrimalCharacter_Destroyed);
	}
}
