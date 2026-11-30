from bakelib.bakebooks.environ import (
    BaseEnv,
    DevEnvBakebook,
    EnvBakebook,
    ProdEnvBakebook,
    StagingEnvBakebook,
)


class DevEnvBB(DevEnvBakebook, EnvBakebook[BaseEnv]):
    pass


class StagingEnvBB(StagingEnvBakebook, EnvBakebook[BaseEnv]):
    pass


class ProdEnvBB(ProdEnvBakebook, EnvBakebook[BaseEnv]):
    pass
