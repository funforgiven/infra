{ config, ... }:
{
  perSystem.files.file."THIRD_PARTY_NOTICES.md".text = config.repository.thirdPartyNotices;
}
